import time
import threading
import mysql.connector
import os
import subprocess
import sys
import ssl
import json # Resume state save karne ke liye
from datetime import datetime
import random

# --- Selenium Imports ---
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.keys import Keys
from selenium.common.exceptions import WebDriverException, TimeoutException, NoSuchWindowException
from webdriver_manager.chrome import ChromeDriverManager
from webdriver_manager.core.os_manager import ChromeType
from selenium.webdriver.common.action_chains import ActionChains
import urllib3

from PyQt6.QtWidgets import QFileDialog, QMessageBox, QInputDialog
from PyQt6.QtCore import pyqtSignal as Signal, QObject

# SSL Context Hack: Global SSL Verification Bypass (Download fix)
try:
    _create_unverified_https_context = ssl._create_unverified_context
except AttributeError:
    pass
else:
    ssl._create_default_https_context = _create_unverified_https_context

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

try:
    import pandas as pd
except ImportError:
    try:
        print("Required libraries not found. Installing pandas and openpyxl...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pandas", "openpyxl"])
        import pandas as pd
        print("Libraries installed successfully!")
    except Exception as e:
        pd = None
        print(f"Auto-install failed: {e}. Please install manually using 'pip install pandas openpyxl'")

from windows import (AddNewUserDialog, ModelGroupMasterDialog, 
                     ColorMasterDialog, FinanceMasterDialog, 
                     ModelMasterDialog, BranchSelectionDialog, HiRiseIdsDialog,
                     VehicleStockWindow, EmployeeMasterDialog, SystemSecurityDialog, 
                     StockTransferredReportWindow, DatabaseBackupDialog, StaticMasterDialog, 
                     HMSISchemeMasterDialog)

class HiRiseAutomation(QObject):
    # Signals for UI updates from background threads
    status_updated = Signal(str)
    error_occurred = Signal(str, str)
    info_occurred = Signal(str, str)
    warning_occurred = Signal(str, str)
    ask_verification = Signal(object, object, bool) # df, callback, show_ordering
    branch_updated = Signal(str, str)

    def __init__(self):
        super().__init__()
        self.driver = None
        self.wait = None
        self.username = ""
        self.user_full_name = ""
        # MySQL Database Configuration (XAMPP Default)
        self.db_config = {
            'host': 'localhost',
            'user': 'root',
            'password': '',
            'database': 'hirise_automation',
            'port': 3306
        }
        
        self.init_database()
        self.otp = ""
        self.current_branch = None
        self.keep_alive_active = False # Anti-Logout flag
        self.automation_lock = threading.Lock() # Selenium Browser को एक साथ कई टास्क से बचाने के लिए
        self.is_task_running = False # यह चेक करने के लिए कि कोई काम पहले से तो नहीं चल रहा
        self.is_paused = False # Pause/Play के लिए फ्लैग
        self.cancel_requested = False # पूरी तरह Stop/Cancel करने के लिए फ्लैग

    def has_permission(self, module, permission):
        """Check if the current user has a specific permission in the database."""
        if self.username in ["Dhaval", "admin"]:
            return True
        try:
            conn = self.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM UserRights WHERE UserID=%s AND Module=%s AND Permission=%s", (self.username, module, permission))
            res = cursor.fetchone()[0] > 0
            conn.close()
            return res
        except:
            return False

    # --- Resume Helper Functions ---
    def get_resume_state(self):
        try:
            if os.path.exists("transfer_state.json"):
                with open("transfer_state.json", "r") as f:
                    return json.load(f)
        except: pass
        return None

    def save_resume_state(self, file_path, branch, index):
        try:
            data = {"file": file_path, "branch": branch, "index": index}
            with open("transfer_state.json", "w") as f:
                json.dump(data, f)
        except: pass

    def clear_resume_state(self):
        try:
            if os.path.exists("transfer_state.json"):
                os.remove("transfer_state.json")
        except: pass

    def pause_automation(self):
        self.is_paused = True
        self.update_status("Automation Paused... ⏸️ (Press Play to resume)")

    def resume_automation(self):
        self.is_paused = False
        self.update_status("Automation Resumed... ▶️")

    def stop_automation(self):
        self.cancel_requested = True
        self.is_paused = False # अगर Pause में Stop किया, तो लूप से बाहर निकालने के लिए इसे False करना ज़रूरी है
        self.update_status("Stopping automation... 🛑")
        
    def reset_browser_state(self):
        """ब्राउज़र के पुराने Pause/Stop स्टेट को क्लियर करना ताकि नया टास्क सही से शुरू हो सके"""
        if self.driver:
            try:
                self.driver.execute_script("sessionStorage.removeItem('hiRiseState'); if(window.hiRiseAutomationState) window.hiRiseAutomationState.action = 'running';")
            except:
                pass

    def sync_browser_controls(self, status_text="Running..."):
        """ब्राउज़र के अंदर Play/Pause/Stop बटन्स डालना और Python के साथ तालमेल बिठाना"""
        if not self.driver: return
        try:
            # JavaScript के लिए सिंगल कोट्स (') और नई लाइन (\n) को सुरक्षित करना
            safe_text = str(status_text).replace("'", "\\'").replace("\n", " ")
            js_code = """
            // 1. Session Storage से पुराना स्टेट रिकवर करें (ताकि पेज रीलोड होने पर भी बटन का असर रहे)
            let savedState = sessionStorage.getItem('hiRiseState');
            if (!savedState) {
                savedState = 'running';
                sessionStorage.setItem('hiRiseState', savedState);
            }
            
            // Check if user manually closed the panel
            let isHidden = sessionStorage.getItem('hiRisePanelHidden') === 'true';
            let isTransparent = sessionStorage.getItem('hiRisePanelTransparent') === 'true';
            
            if (!window.hiRiseAutomationState) { 
                window.hiRiseAutomationState = { action: savedState }; 
            } else if (savedState === 'running' && window.hiRiseAutomationState.action === 'paused') {
                // FIX: sessionStorage me 'running' hai but window me 'paused' — sync karo
                window.hiRiseAutomationState.action = 'running';
            }
            
            let panel = document.getElementById('hirise-control-panel');
            if (!panel) {
                panel = document.createElement('div');
                panel.id = 'hirise-control-panel';
                panel.style.cssText = 'position:fixed; bottom:30px; right:30px; z-index:999999; background:white; border:2px solid #3498db; padding:10px; border-radius:8px; box-shadow: 0px 4px 6px rgba(0,0,0,0.3); font-family:Arial; min-width: 220px; text-align:center; cursor:move; user-select:none; transition: opacity 0.3s ease;';
                if (isHidden) {
                    panel.style.display = 'none';
                }
                if (isTransparent) {
                    panel.style.opacity = '0.5';
                }
                panel.innerHTML = `
                    <style>
                        .hr-btn { color: white; border: none; padding: 6px 12px; cursor: pointer; border-radius: 4px; font-weight: bold; transition: all 0.2s ease; box-shadow: 0 2px 4px rgba(0,0,0,0.2); }
                        .hr-btn:active { transform: scale(0.92); box-shadow: none; }
                        #hr-btn-play { background: #27ae60; }
                        #hr-btn-play:hover { background: #219a52; }
                        #hr-btn-pause { background: #f39c12; }
                        #hr-btn-pause:hover { background: #e67e22; }
                        #hr-btn-stop { background: #e74c3c; }
                        #hr-btn-stop:hover { background: #c0392b; }
                        #hr-btn-close { position:absolute; top:4px; right:8px; cursor:pointer; font-weight:bold; color:#e74c3c; font-size:14px; transition: transform 0.2s; }
                        #hr-btn-close:hover { color:#c0392b; transform: scale(1.2); }
                        #hr-btn-opacity { position:absolute; top:4px; right:28px; cursor:pointer; font-size:14px; transition: transform 0.2s; }
                        #hr-btn-opacity:hover { transform: scale(1.2); }
                    </style>
                    <div id="hr-btn-close" title="Close Panel">✖</div>
                    <div id="hr-btn-opacity" title="Toggle Transparency">🌗</div>
                    <b style="color:#2c3e50; margin-bottom:5px; display:block; font-size:14px;">⚙️ Auto Control</b>
                    <div id="hr-status-text" style="color:#e67e22; font-size:13px; margin-bottom:10px; font-weight:bold; background:#fef5e7; padding:4px; border-radius:4px; border:1px solid #fdebd0;">%STATUS%</div>
                    <div style="display:flex; gap:8px; justify-content:center;">
                        <button id="hr-btn-play" class="hr-btn">▶ Play</button>
                        <button id="hr-btn-pause" class="hr-btn">⏸ Pause</button>
                        <button id="hr-btn-stop" class="hr-btn">🛑 Stop</button>
                    </div>
                `;
                document.body.appendChild(panel);

                // --- Make Control Panel Draggable ---
                let isDragging = false, offsetX, offsetY;
                panel.addEventListener('mousedown', function(e) {
                    if (e.target.tagName.toUpperCase() === 'BUTTON' || e.target.id === 'hr-btn-close' || e.target.id === 'hr-btn-opacity') return; // बटन्स पर क्लिक करने पर ड्रैग न हो
                    isDragging = true;
                    let rect = panel.getBoundingClientRect();
                    offsetX = e.clientX - rect.left;
                    offsetY = e.clientY - rect.top;
                });
                document.addEventListener('mousemove', function(e) {
                    if (!isDragging) return;
                    panel.style.left = (e.clientX - offsetX) + 'px';
                    panel.style.top = (e.clientY - offsetY) + 'px';
                    panel.style.bottom = 'auto'; // ड्रैग करने पर बॉटम लॉक हटाना
                    panel.style.right = 'auto';  // ड्रैग करने पर राइट लॉक हटाना
                });
                document.addEventListener('mouseup', function() { isDragging = false; });

                document.getElementById('hr-btn-play').onclick = () => { 
                    window.hiRiseAutomationState.action = 'running'; 
                    sessionStorage.setItem('hiRiseState', 'running');
                    let st = document.getElementById('hr-status-text');
                    if(st) st.innerText = '▶️ Resuming...';
                };
                document.getElementById('hr-btn-pause').onclick = () => { 
                    window.hiRiseAutomationState.action = 'paused'; 
                    sessionStorage.setItem('hiRiseState', 'paused');
                    let st = document.getElementById('hr-status-text');
                    if(st) st.innerText = '⏸️ Pausing after current step...';
                };
                document.getElementById('hr-btn-stop').onclick = () => { 
                    window.hiRiseAutomationState.action = 'stopped'; 
                    sessionStorage.setItem('hiRiseState', 'stopped');
                    let st = document.getElementById('hr-status-text');
                    if(st) st.innerText = '🛑 Stopping...';
                };
                document.getElementById('hr-btn-close').onclick = () => { 
                    panel.style.display = 'none'; 
                    sessionStorage.setItem('hiRisePanelHidden', 'true');
                };
                document.getElementById('hr-btn-opacity').onclick = () => {
                    if (panel.style.opacity === '0.5') {
                        panel.style.opacity = '1';
                        sessionStorage.setItem('hiRisePanelTransparent', 'false');
                    } else {
                        panel.style.opacity = '0.5';
                        sessionStorage.setItem('hiRisePanelTransparent', 'true');
                    }
                };

                // Shortcut key to show panel again (Ctrl + Shift + X)
                document.addEventListener('keydown', function(e) {
                    if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === 'x') {
                        let p = document.getElementById('hirise-control-panel');
                        if (p) {
                            p.style.display = 'block';
                            sessionStorage.setItem('hiRisePanelHidden', 'false');
                        }
                    }
                });
            } else {
                let statusEl = document.getElementById('hr-status-text');
                if(statusEl) { 
                    let currentText = statusEl.innerText;
                    // अगर यूज़र ने बटन दबाया है, तो उसका मैसेज तुरंत ओवरराइड न करें
                    if(!currentText.includes('Pausing after') && !currentText.includes('Stopping') && !currentText.includes('Resuming')) {
                        statusEl.innerText = '%STATUS%'; 
                    }
                }
            }
            return window.hiRiseAutomationState.action;
            """.replace('%STATUS%', safe_text)
            browser_state = self.driver.execute_script(js_code)
            
            # Browser से Python की तरफ Sync (अगर ब्राउज़र में बटन दबाया गया हो)
            if browser_state == 'paused' and not self.is_paused:
                self.pause_automation()
            elif browser_state == 'running' and self.is_paused:
                self.resume_automation()
            elif browser_state == 'stopped' and not self.cancel_requested:
                self.stop_automation()
                
        except Exception:
            # Fallback: agar main JS fail ho (alert/page load), toh sessionStorage se check karo
            if self.is_paused:
                try:
                    fallback_state = self.driver.execute_script("return sessionStorage.getItem('hiRiseState');")
                    if fallback_state == 'running':
                        self.is_paused = False
                        self.update_status("Automation Resumed... ▶️")
                    elif fallback_state == 'stopped':
                        self.cancel_requested = True
                        self.is_paused = False
                except:
                    pass

    # -------------------------------

    def get_db_connection(self):
        try:
            return mysql.connector.connect(**self.db_config)
        except mysql.connector.Error as err:
            if err.errno == 1049:
                temp_config = self.db_config.copy()
                del temp_config['database']
                conn = mysql.connector.connect(**temp_config)
                cursor = conn.cursor()
                cursor.execute(f"CREATE DATABASE {self.db_config['database']}")
                conn.close()
                return mysql.connector.connect(**self.db_config)
            else:
                raise err

    def init_database(self):
        try:
            conn = self.get_db_connection()
            cursor = conn.cursor()
            
            # Users Table Check/Create
            try:
                cursor.execute("SELECT * FROM Users LIMIT 1")
                cursor.fetchall()
                
                # Naye columns check karein aur agar nahi hain toh add karein
                new_user_cols = {
                    "FirstName": "VARCHAR(100)", "Surname": "VARCHAR(100)", "MobileNo": "VARCHAR(20)"
                }
                for col_name, col_type in new_user_cols.items():
                    try:
                        cursor.execute(f"SELECT {col_name} FROM Users LIMIT 1")
                        cursor.fetchall()
                    except:
                        cursor.execute(f"ALTER TABLE Users ADD COLUMN {col_name} {col_type}")
                        conn.commit()
            except:
                cursor.execute("CREATE TABLE Users (UserID VARCHAR(50) PRIMARY KEY, Password VARCHAR(50), FirstName VARCHAR(100), Surname VARCHAR(100), MobileNo VARCHAR(20))")
                conn.commit()

            # Ensure default users exist (Fix for Login Error)
            default_users = [('admin', 'admin123'), ('Dhaval', 'Harshu@9915')]
            for u, p in default_users:
                cursor.execute("SELECT UserID FROM Users WHERE UserID = %s", (u,))
                if not cursor.fetchone():
                    cursor.execute("INSERT INTO Users (UserID, Password) VALUES (%s, %s)", (u, p))
                    conn.commit()
                else:
                    cursor.execute("UPDATE Users SET Password = %s WHERE UserID = %s", (p, u))
                    conn.commit()

            # Branches Table Check/Create
            try:
                cursor.execute("SELECT * FROM Branches LIMIT 1")
                cursor.fetchall()
                try:
                    cursor.execute("SELECT Position FROM Branches")
                    cursor.fetchall()
                except:
                    cursor.execute("ALTER TABLE Branches ADD COLUMN Position VARCHAR(100)")
                    conn.commit()
                
                try:
                    cursor.execute("SELECT OrderIndex FROM Branches LIMIT 1")
                    cursor.fetchall()
                except:
                    cursor.execute("ALTER TABLE Branches ADD COLUMN OrderIndex INT AUTO_INCREMENT UNIQUE")
                    conn.commit()
            except:
                cursor.execute("CREATE TABLE Branches (BranchCode VARCHAR(50) PRIMARY KEY, BranchName VARCHAR(100), Position VARCHAR(100), DealerName VARCHAR(100), OrderIndex INT AUTO_INCREMENT UNIQUE)")
                conn.commit()

            # Ensure correct branches exist in Database (Data fetched from Branch.jpg)
            default_branches = [
                ('GJ010001', 'LALDARWAJA', 'HMSI-Sal-W-GJ-GJ010001-Ahemdabad-DSM', 'UNIVERSAL AUTO PRODUCTS'),
                ('GJ01BA01', 'Odhav', 'HMSI-Sal-W-GJ-GJ01BA01-Odhav-DSM', 'UNIVERSAL AUTO PRODUCTS'),
                ('GJ01BB01', 'Naroda', 'HMSI-Sal-W-GJ-GJ01BB01-Naroda-DSM', 'UNIVERSAL AUTO PRODUCTS'),
                ('GJ01BC01', 'Bapunagar', 'HMSI-Sal-W-GJ-GJ01BC01-Bapunagar-DSM', 'UNIVERSAL AUTO PRODUCTS'),
                ('GJ01BD01', 'Paldi', 'HMSI-Sal-W-GJ-GJ01BD01-Paldi-DSM', 'UNIVERSAL AUTO PRODUCTS'),
                ('GJ01BE01', 'Saraspur', 'HMSI-Sal-W-GJ-GJ01BE01-Saraspur-DSM', 'UNIVERSAL AUTO PRODUCTS'),
                ('GJ01SA01', 'Master Honda', 'HMSI-Sal-W-GJ-GJ01SA01-VIRAMGAM-DSM', 'UNIVERSAL AUTO PRODUCTS')
            ]
            
            for b_code, b_name, b_pos, b_dlr in default_branches:
                # Pehle check karein ki kya ye BranchName kisi purane (dummy) code se save hai?
                cursor.execute("SELECT BranchCode FROM Branches WHERE BranchName = %s", (b_name,))
                row = cursor.fetchone()
                
                if row:
                    old_code = row[0]
                    if old_code != b_code:
                        # Purane galat code ko naye sahi (GJ...) code se replace kar do
                        try:
                            cursor.execute("UPDATE Branches SET BranchCode=%s, Position=%s, DealerName=%s WHERE BranchName=%s", (b_code, b_pos, b_dlr, b_name))
                        except mysql.connector.Error as e:
                            if e.errno == 1062: # Duplicate Entry issue handling
                                cursor.execute("DELETE FROM Branches WHERE BranchName=%s", (b_name,))
                                cursor.execute("INSERT INTO Branches (BranchCode, BranchName, Position, DealerName) VALUES (%s, %s, %s, %s)", (b_code, b_name, b_pos, b_dlr))
                    else:
                        # Code sahi hai, bas Position aur Dealer Name update kar do (In case purane me khali ho)
                        cursor.execute("UPDATE Branches SET Position=%s, DealerName=%s WHERE BranchCode=%s", (b_pos, b_dlr, b_code))
                else:
                    # Agar bilkul nahi hai toh naya insert karo
                    # Pehle check kar lo same code se to kuch nahi hai
                    cursor.execute("SELECT BranchName FROM Branches WHERE BranchCode = %s", (b_code,))
                    if not cursor.fetchone():
                        cursor.execute("INSERT INTO Branches (BranchCode, BranchName, Position, DealerName) VALUES (%s, %s, %s, %s)", (b_code, b_name, b_pos, b_dlr))
                        
                conn.commit()

            # ModelGroups Table Check/Create
            try:
                cursor.execute("SELECT * FROM ModelGroups LIMIT 1")
                cursor.fetchall()
            except:
                cursor.execute("CREATE TABLE ModelGroups (GroupCode VARCHAR(50) PRIMARY KEY, GroupName VARCHAR(100))")
                conn.commit()

            # Colors Table Check/Create
            try:
                cursor.execute("SELECT * FROM Colors LIMIT 1")
                cursor.fetchall()
            except:
                cursor.execute("CREATE TABLE Colors (ColorID VARCHAR(50) PRIMARY KEY, ColorName VARCHAR(100))")
                conn.commit()

            # Finance Table Check/Create
            try:
                cursor.execute("SELECT * FROM Finance LIMIT 1")
                cursor.fetchall()
            except:
                cursor.execute("CREATE TABLE Finance (FinanceCode VARCHAR(50) PRIMARY KEY, FinanceName VARCHAR(100))")
                conn.commit()

            # HMSISchemes Table Check/Create
            try:
                cursor.execute("SELECT * FROM HMSISchemes LIMIT 1")
                cursor.fetchall()
                # Agar purani galat table ban chuki hai, to use drop karke nayi banayenge
                try:
                    cursor.execute("SELECT SchemeCode FROM HMSISchemes LIMIT 1")
                    cursor.fetchall()
                except:
                    cursor.execute("DROP TABLE HMSISchemes")
                    cursor.execute("CREATE TABLE HMSISchemes (SchemeCode VARCHAR(50) PRIMARY KEY, SchemeName VARCHAR(100))")
                    conn.commit()
            except:
                cursor.execute("CREATE TABLE HMSISchemes (SchemeCode VARCHAR(50) PRIMARY KEY, SchemeName VARCHAR(100))")
                conn.commit()

            # Employees Table Check/Create/Update
            try:
                cursor.execute("SELECT * FROM Employees LIMIT 1")
                cursor.fetchall()
                new_columns = {
                    "Department": "VARCHAR(100)", "Designation": "VARCHAR(100)",
                    "Address1": "VARCHAR(255)", "Address2": "VARCHAR(255)",
                    "City": "VARCHAR(50)", "State": "VARCHAR(50)",
                    "PostalCode": "VARCHAR(20)", "Country": "VARCHAR(50)",
                    "Memo": "TEXT", "HomePhone": "VARCHAR(20)",
                    "WorkPhone": "VARCHAR(20)", "MobileNo": "VARCHAR(20)",
                    "FaxNo": "VARCHAR(20)", "EmailID": "VARCHAR(100)",
                    "Gender": "VARCHAR(20)", "DOB": "DATE",
                    "DOH": "DATE", "DOR": "DATE", "AadharNo": "VARCHAR(20)",
                    "Status": "VARCHAR(20)"
                }
                for col_name, col_type in new_columns.items():
                    try:
                        cursor.execute(f"SELECT {col_name} FROM Employees LIMIT 1")
                        cursor.fetchall()
                    except:
                        cursor.execute(f"ALTER TABLE Employees ADD COLUMN {col_name} {col_type}")
                        conn.commit()
            except:
                cursor.execute("""
                    CREATE TABLE Employees (
                        EmployeeID VARCHAR(50) PRIMARY KEY, EmployeeName VARCHAR(100),
                        Department VARCHAR(100), Designation VARCHAR(100), Address1 VARCHAR(255),
                        Address2 VARCHAR(255), City VARCHAR(50), State VARCHAR(50),
                        PostalCode VARCHAR(20), Country VARCHAR(50), Memo TEXT,
                        HomePhone VARCHAR(20), WorkPhone VARCHAR(20), MobileNo VARCHAR(20),
                        FaxNo VARCHAR(20), EmailID VARCHAR(100), Gender VARCHAR(20),
                        DOB DATE, DOH DATE, DOR DATE, AadharNo VARCHAR(20), Status VARCHAR(20)
                    )
                """)
                conn.commit()

            # ModelMaster Table Check/Create
            try:
                cursor.execute("SELECT * FROM ModelMaster LIMIT 1")
                cursor.fetchall()
                try:
                    cursor.execute("SELECT ModelCategory FROM ModelMaster")
                    cursor.fetchall()
                except:
                    cursor.execute("ALTER TABLE ModelMaster ADD COLUMN ModelCategory VARCHAR(100)")
                    conn.commit()
                
                # Ensure ModelVariant column exists
                try:
                    cursor.execute("SELECT ModelVariant FROM ModelMaster")
                    cursor.fetchall()
                except:
                    cursor.execute("ALTER TABLE ModelMaster ADD COLUMN ModelVariant VARCHAR(100)")
                    conn.commit()

                # Ensure MTOC column exists
                try:
                    cursor.execute("SELECT MTOC FROM ModelMaster")
                    cursor.fetchall()
                except:
                    cursor.execute("ALTER TABLE ModelMaster ADD COLUMN MTOC VARCHAR(100)")
                    conn.commit()

                # Ensure DescriptionName column exists
                try:
                    cursor.execute("SELECT DescriptionName FROM ModelMaster")
                    cursor.fetchall()
                except:
                    cursor.execute("ALTER TABLE ModelMaster ADD COLUMN DescriptionName VARCHAR(100)")
                    conn.commit()

                # Ensure HSNNo column exists
                try:
                    cursor.execute("SELECT HSNNo FROM ModelMaster")
                    cursor.fetchall()
                except:
                    cursor.execute("ALTER TABLE ModelMaster ADD COLUMN HSNNo VARCHAR(50)")
                    conn.commit()

                # Ensure ColorName column exists
                try:
                    cursor.execute("SELECT ColorName FROM ModelMaster")
                    cursor.fetchall()
                except:
                    cursor.execute("ALTER TABLE ModelMaster ADD COLUMN ColorName VARCHAR(100)")
                    conn.commit()

                # Ensure TypeName column exists
                try:
                    cursor.execute("SELECT TypeName FROM ModelMaster")
                    cursor.fetchall()
                except:
                    cursor.execute("ALTER TABLE ModelMaster ADD COLUMN TypeName VARCHAR(100)")
                    conn.commit()
                
                # Fix: Remove Primary Key from ModelCode to allow duplicates
                try:
                    cursor.execute("DROP INDEX PrimaryKey ON ModelMaster")
                    conn.commit()
                except:
                    pass
                try:
                    cursor.execute("ALTER TABLE ModelMaster ADD CONSTRAINT PrimaryKey PRIMARY KEY (MTOC)")
                    conn.commit()
                except:
                    pass
            except:
                cursor.execute("CREATE TABLE ModelMaster (ModelNo VARCHAR(50), ModelCode VARCHAR(50), ModelName VARCHAR(100), ModelVariant VARCHAR(100), TypeName VARCHAR(100), ColorName VARCHAR(100), ModelCategory VARCHAR(100), MTOC VARCHAR(100) PRIMARY KEY, DescriptionName VARCHAR(100), HSNNo VARCHAR(50))")
                conn.commit()

            # VehicleStock Table Check/Create
            try:
                cursor.execute("SELECT * FROM VehicleStock LIMIT 1")
                cursor.fetchall()
                try:
                    cursor.execute("SELECT MTOC FROM VehicleStock")
                    cursor.fetchall()
                except:
                    cursor.execute("ALTER TABLE VehicleStock ADD COLUMN MTOC VARCHAR(100)")
                    conn.commit()
                try:
                    cursor.execute("SELECT DescriptionName FROM VehicleStock")
                    cursor.fetchall()
                except:
                    cursor.execute("ALTER TABLE VehicleStock ADD COLUMN DescriptionName VARCHAR(100)")
                    conn.commit()
                
                # Fix: Force update column size individually to ensure full VIN storage
                try:
                    cursor.execute("ALTER TABLE VehicleStock MODIFY COLUMN FrameNo VARCHAR(100)")
                    conn.commit()
                except: 
                    pass

                try:
                    cursor.execute("ALTER TABLE VehicleStock MODIFY COLUMN EngineNo VARCHAR(100)")
                    conn.commit()
                except:
                    pass
            except:
                cursor.execute("CREATE TABLE VehicleStock (CustomerName VARCHAR(100), ModelCategory VARCHAR(100), ModelCode VARCHAR(50), ModelName VARCHAR(100), ModelVariant VARCHAR(100), FrameNo VARCHAR(100), EngineNo VARCHAR(100), Color VARCHAR(100), ColorCode VARCHAR(50), TypeName VARCHAR(100), DescriptionName VARCHAR(100), MTOC VARCHAR(100), TransferOrderNo VARCHAR(50), OrderStatus VARCHAR(100), OrderType VARCHAR(100), DateOfOrderPlacement VARCHAR(100), ProcessShipmentDate VARCHAR(100), InventoryLocation VARCHAR(100), NetworkName VARCHAR(100), NetworkCode VARCHAR(100), NetworkType VARCHAR(100), KeyNo VARCHAR(50), BatteryNo VARCHAR(50), BookingRef VARCHAR(100), ExShowroomPrice VARCHAR(50), PhysicalStatus VARCHAR(100), VehicleStatus VARCHAR(100), SystemTransferDate DATE)")
                conn.commit()

            # Rename ChassisStatus to TransferOrderNo if it exists
            try:
                cursor.execute("SHOW COLUMNS FROM VehicleStock LIKE 'ChassisStatus'")
                if cursor.fetchone():
                    cursor.execute("ALTER TABLE VehicleStock CHANGE ChassisStatus TransferOrderNo VARCHAR(50)")
                    conn.commit()
            except: pass

            # Ensure all new columns exist (Update for existing table)
            new_vs_cols = {
                "CustomerName": "VARCHAR(100)", "ModelCode": "VARCHAR(50)",
                "ColorCode": "VARCHAR(50)", "TransferOrderNo": "VARCHAR(50)",
                "OrderStatus": "VARCHAR(100)", "OrderType": "VARCHAR(100)",
                "DateOfOrderPlacement": "VARCHAR(100)", "ProcessShipmentDate": "VARCHAR(100)",
                "KeyNo": "VARCHAR(50)", "BatteryNo": "VARCHAR(50)",
                "BookingRef": "VARCHAR(100)", "ExShowroomPrice": "VARCHAR(50)",
                "VehicleStatus": "VARCHAR(100)",
                "SystemTransferDate": "DATE",
                "TransferredBy": "VARCHAR(100)"
            }
            
            for col, dtype in new_vs_cols.items():
                try:
                    cursor.execute(f"SELECT {col} FROM VehicleStock LIMIT 1")
                    cursor.fetchall()
                except:
                    try:
                        cursor.execute(f"ALTER TABLE VehicleStock ADD COLUMN {col} {dtype}")
                    except: pass
                conn.commit()

            # Alerts Table Check/Create
            try:
                cursor.execute("SELECT * FROM Alerts LIMIT 1")
                cursor.fetchall()
            except:
                cursor.execute("CREATE TABLE Alerts (AlertID INT AUTO_INCREMENT PRIMARY KEY, Message TEXT, PostedDate DATETIME, PostedBy VARCHAR(50))")
                cursor.execute("INSERT INTO Alerts (Message, PostedDate, PostedBy) VALUES ('Welcome to HiRise Automation System. Check here for important updates.', NOW(), 'System')")
                conn.commit()

            # HiRise Credentials Table
            try:
                cursor.execute("SELECT * FROM HiRiseCredentials LIMIT 1")
                cursor.fetchall()
                try:
                    cursor.execute("SELECT BranchCode FROM HiRiseCredentials")
                    cursor.fetchall()
                except:
                    cursor.execute("ALTER TABLE HiRiseCredentials ADD COLUMN BranchCode VARCHAR(50)")
                    cursor.execute("ALTER TABLE HiRiseCredentials ADD COLUMN BranchName VARCHAR(100)")
                    cursor.execute("ALTER TABLE HiRiseCredentials ADD COLUMN Position VARCHAR(100)")
                    cursor.execute("ALTER TABLE HiRiseCredentials ADD COLUMN DealerName VARCHAR(100)")
                    conn.commit()
            except:
                cursor.execute("""
                    CREATE TABLE HiRiseCredentials (
                        id INT PRIMARY KEY,
                        hirise_user VARCHAR(100),
                        hirise_pass VARCHAR(100),
                        hirise_otp VARCHAR(50),
                        BranchCode VARCHAR(50),
                        BranchName VARCHAR(100),
                        Position VARCHAR(100),
                        DealerName VARCHAR(100)
                    )
                """)
                conn.commit()
                
            # UserRights Table Check/Create
            try:
                cursor.execute("SELECT * FROM UserRights LIMIT 1")
                cursor.fetchall()
            except:
                cursor.execute("CREATE TABLE UserRights (UserID VARCHAR(50), Module VARCHAR(100), Permission VARCHAR(100))")
                conn.commit()

            # SystemSettings Table Check/Create
            try:
                cursor.execute("SELECT * FROM SystemSettings LIMIT 1")
                cursor.fetchall()
            except:
                cursor.execute("CREATE TABLE SystemSettings (SettingKey VARCHAR(50) PRIMARY KEY, SettingValue VARCHAR(100))")
                conn.commit()

            # पुराने डेटाबेस से 'Dhaval' वाली HiRise ID को डिलीट करने के लिए
            try:
                cursor.execute("DELETE FROM HiRiseCredentials WHERE hirise_user = 'Dhaval'")
                conn.commit()
            except:
                pass

            conn.close()
        except Exception as e:
            print(f"Database Init Error: {e}")
            self.error_occurred.emit("Database Error", f"Database connection failed.\nError: {e}\n\nEnsure XAMPP MySQL is running.")

    def launch_browser(self):
        try:
            self.update_status("Verifying Chrome Driver...")
            
            os.environ['WDM_SSL_VERIFY'] = '0'
            
            service = None
            try:
                driver_path = ChromeDriverManager().install()
                service = Service(driver_path)
                self.update_status("Driver Verified. Launching...")
            except Exception as e:
                print(f"Driver Download Error: {e}")
                self.update_status("Download Failed. Trying Direct Launch...")

            options = webdriver.ChromeOptions()
            
            options.add_argument("--start-maximized")
            options.add_argument("--ignore-certificate-errors")
            options.add_argument("--remote-allow-origins=*")
            options.add_argument("--disable-notifications")
            
            # --- Master Fix for 90% Zoom (Browser Engine Level Scaling) ---
            options.add_argument("--force-device-scale-factor=0.9")
            
            options.add_experimental_option("detach", True)
            options.add_experimental_option("excludeSwitches", ["enable-logging"])
            
            if service:
                self.driver = webdriver.Chrome(service=service, options=options)
            else:
                self.driver = webdriver.Chrome(options=options)
            self.wait = WebDriverWait(self.driver, 40) # 40 seconds ka wait time (slow portal ke liye badhaya gaya)
            self.update_status("Browser Launched Successfully")
        except Exception as e:
            self.update_status("Error: Browser Launch Failed")
            self.error_occurred.emit("Browser Error", f"Chrome Driver Error:\n{e}\n\nCheck Internet or Chrome Installation.")
            self.driver = None

    def update_status(self, message):
        """Emit signal to update GUI Status Bar"""
        self.status_updated.emit(message)

    def wait_for_portal_load(self, timeout=30):
        """Wait for Siebel portal to finish loading (handles slow net/spinners)."""
        if not self.driver: return
        try:
            js_wait = """
                var ready = document.readyState === 'complete';
                var jqReady = (typeof jQuery === 'undefined') || (jQuery.active === 0);
                var siebelReady = (typeof SiebelApp === 'undefined') || 
                                  (typeof SiebelApp.S_App === 'undefined') || 
                                  (typeof SiebelApp.S_App.uiStatus === 'undefined') || 
                                  (!SiebelApp.S_App.uiStatus.IsBusy());
                return ready && jqReady && siebelReady;
            """
            WebDriverWait(self.driver, timeout).until(lambda d: d.execute_script(js_wait))
            WebDriverWait(self.driver, 3).until_not(EC.presence_of_element_located((By.XPATH, "//div[contains(@class, 'siebui-busy') or contains(@class, 'siebui-mask')]")))
        except Exception:
            pass # Timeout hone par gracefully aage badh jayega

    def login(self, user=None, pwd=None, otp_val=None):
        try:
            # Load credentials from the database
            hirise_user = user
            hirise_pass = pwd
            hirise_otp = otp_val if otp_val is not None else ""
            
            if not hirise_user or not hirise_pass:
                try:
                    conn = self.get_db_connection()
                    cursor = conn.cursor()
                    cursor.execute("SELECT hirise_user, hirise_pass, hirise_otp FROM HiRiseCredentials ORDER BY id ASC LIMIT 1")
                    row = cursor.fetchone()
                    conn.close()
                    if row:
                        hirise_user, hirise_pass, hirise_otp = row
                except Exception as e:
                    self.update_status(f"Warning: Could not load HiRise credentials from DB: {e}")
            
            if not hirise_user or not hirise_pass:
                self.error_occurred.emit("Configuration Error", "HiRise User ID and Password are not set. Please set them in Utility > HI-RISE Id's.")
                return
            self.update_status("Browser launching...")
            
            # --- Safety Check: Verify if Browser is still open ---
            if self.driver is not None:
                try:
                    self.driver.title # Check if window is responsive
                except:
                    self.driver = None # Reset if closed

            if self.driver is None:
                self.launch_browser()

            url = "https://hirise.honda2wheelersindia.com/siebel/app/edealer/enu?SWECmd=Start"
            self.update_status("Opening HiRise URL...")
            self.driver.get(url)

            # --- Login Retry Loop (Agar wapas login page par aa jaye) ---
            for login_cycle in range(4):
                try:
                    # --- 1. Username ---
                    user_field = self.wait.until(EC.element_to_be_clickable((By.NAME, "SWEUserName")))
                    user_field.clear()
                    user_field.send_keys(hirise_user)

                    # --- 2. Password ---
                    pass_field = self.wait.until(EC.element_to_be_clickable((By.NAME, "SWEPassword")))
                    pass_field.clear()
                    pass_field.send_keys(hirise_pass)

                    # --- 3. Captcha Handling & Login Loop ---
                    self.update_status("Processing Captcha...")

                    max_retries = 5
                    for attempt in range(max_retries):
                        try:
                            # 1. Read Captcha Code (Label id="captchaCode")
                            captcha_label = self.wait.until(EC.visibility_of_element_located((By.ID, "captchaCode")))
                            captcha_text = captcha_label.text.replace(" ", "").strip()

                            # 2. Fill Captcha Input (Input id="s_captcha")
                            captcha_input = self.wait.until(EC.element_to_be_clickable((By.ID, "s_captcha")))
                            captcha_input.clear()
                            captcha_input.send_keys(captcha_text)

                            # --- OTP Filling ---
                            try:
                                otp_field = self.wait.until(EC.element_to_be_clickable((By.NAME, "SWEOtp")))
                                otp_field.clear()
                                otp_field.send_keys(hirise_otp)
                            except Exception as e:
                                pass

                            # 3. Click Login Button
                            login_btn = self.wait.until(EC.element_to_be_clickable((By.ID, "s_swepi_22")))
                            self.driver.execute_script("arguments[0].click();", login_btn)
                            
                            # Wait for processing
                            time.sleep(3)

                            # 4. Check for Error (Alert or Text)
                            error_detected = False
                            try:
                                # Check for Alert with short timeout
                                WebDriverWait(self.driver, 3).until(EC.alert_is_present())
                                alert = self.driver.switch_to.alert
                                if "Enter Correct 4 Digit Code" in alert.text:
                                    alert.accept()
                                    error_detected = True
                                else:
                                    alert.accept()
                            except:
                                pass

                            if error_detected:
                                # Refresh Button Click
                                refresh_btn = self.wait.until(EC.element_to_be_clickable((By.ID, "btnCaptcha")))
                                refresh_btn.click()
                                time.sleep(2)
                                continue # Retry loop
                            else:
                                break # Success assumed

                        except Exception as e:
                            try:
                                self.driver.find_element(By.ID, "btnCaptcha").click()
                                time.sleep(2)
                            except:
                                pass

                    time.sleep(5)
                    
                    # --- Check: Kya hum wapas Login Screen par aa gaye? ---
                    if self.driver.find_elements(By.NAME, "SWEUserName"):
                        self.update_status("Session clash detected. Clearing cookies & retrying...")
                        self.driver.delete_all_cookies()  # Purani cookies delete karna
                        self.driver.get(url)  # Page dobara fresh load karna
                        
                        continue # Loop wapas chalega aur same ID/Pass dalega
                    else:
                        break # Login successful, dashboard aa gaya

                except Exception as e:
                    self.update_status(f"Login cycle error: {e}")
                    time.sleep(2)

            self.update_status("Login Successful! Ready for tasks.")

            # --- Start Anti-Logout (Keep-Alive) Task ---
            if not self.keep_alive_active:
                self.keep_alive_active = True
                threading.Thread(target=self.keep_alive_task, daemon=True).start()

        except Exception as e:
            self.update_status(f"Error during Login: {e}")
            print(f"Login Error Details: {e}")

    def keep_alive_task(self):
        """Background task to prevent auto-logout due to inactivity"""
        while self.keep_alive_active:
            time.sleep(25) # 25 seconds wait (Reduced from 50 to safely prevent 60-sec timeout)
            if self.driver:
                try:
                    # Browser zinda hai ya nahi check karne ke liye title read karein
                    _ = self.driver.title
                    
                    # 1. Check for Timeout Warning Popup/Alert & Auto-Accept it (Non-blocking)
                    try:
                        alert = self.driver.switch_to.alert
                        alert_text = alert.text.lower()
                        if "idle" in alert_text or "time out" in alert_text or "session" in alert_text:
                            alert.accept()
                    except:
                        pass
                        
                    # 2. Simulate real user activity to reset Siebel inactivity timer
                    js_keep_alive = """
                        // Simulate Mouse Movement
                        var ev = new MouseEvent('mousemove', { 'view': window, 'bubbles': true, 'cancelable': true, 'clientX': Math.random() * 100, 'clientY': Math.random() * 100 });
                        document.dispatchEvent(ev);
                        
                        // Simulate harmless Key Press (Shift)
                        var kev = new KeyboardEvent('keydown', { 'bubbles': true, 'cancelable': true, 'key': 'Shift' });
                        document.dispatchEvent(kev);
                        
                        // Try Siebel internal KeepAlive if available
                        if(typeof SiebelApp !== 'undefined' && SiebelApp.EventManager) {
                            try { SiebelApp.EventManager.KeepAlive(); } catch(e) {}
                        }
                    """
                    self.driver.execute_script(js_keep_alive)
                    
                except Exception as e:
                    # Agar browser band ho gaya ho ya connection toot gaya ho to loop rok dein
                    if "disconnected" in str(e).lower() or "invalid session" in str(e).lower() or "no such window" in str(e).lower():
                        self.keep_alive_active = False
                        self.driver = None
            else:
                self.keep_alive_active = False

    def set_siebel_dropdown(self, input_name, target_value, icon_id=None, max_retries=3):
        """
        Robust helper to select a value from a Siebel dropdown.
        It first tries to type and TAB (fastest), then falls back to clicking the UI list.
        """
        if not icon_id:
            icon_id = f"{input_name}_icon"
            
        try:
            input_element = self.wait.until(EC.presence_of_element_located((By.NAME, input_name)))
            
            for attempt in range(max_retries):
                # 1. Check current value safely
                current_value = input_element.get_attribute("value") or input_element.get_attribute("title") or self.driver.execute_script("return arguments[0].value;", input_element) or ""
                if str(current_value).strip().upper() == str(target_value).upper():
                    self.update_status(f"Value '{target_value}' successfully verified.")
                    try:
                        input_element.send_keys(Keys.TAB)
                    except: pass
                    return True
                    
                self.update_status(f"Setting dropdown '{input_name}' to '{target_value}' (Attempt {attempt+1})...")
                
                # Strategy 1: Direct Type & TAB (Works on many Siebel fields)
                try:
                    input_element.click()
                    time.sleep(0.2)
                    input_element.send_keys(Keys.CONTROL, 'a')
                    input_element.send_keys(Keys.BACKSPACE)
                    input_element.send_keys(target_value)
                    input_element.send_keys(Keys.TAB)
                    time.sleep(1)
                except: pass
                
                check_val = input_element.get_attribute("value") or input_element.get_attribute("title") or self.driver.execute_script("return arguments[0].value;", input_element) or ""
                if str(check_val).strip().upper() == str(target_value).upper():
                    return True
                
                # Strategy 2: Click Icon and Select from Autocomplete
                try:
                    icon_element = self.wait.until(EC.element_to_be_clickable((By.ID, icon_id)))
                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", icon_element)
                    time.sleep(0.2)
                    try:
                        icon_element.click()
                    except:
                        self.driver.execute_script("arguments[0].click();", icon_element)
                    time.sleep(0.8) # Wait for dropdown
                    
                    # Search in the visible autocomplete list
                    xpath_visible = f"//ul[contains(@class, 'ui-autocomplete') and contains(@style, 'display: block')]//div[text()='{target_value}']"
                    try:
                        opt = self.driver.find_element(By.XPATH, xpath_visible)
                        self.driver.execute_script("arguments[0].click();", opt)
                    except:
                        opts = self.driver.find_elements(By.XPATH, f"//div[contains(@class, 'ui-menu-item-wrapper') and text()='{target_value}']")
                        if opts:
                            self.driver.execute_script("arguments[0].click();", opts[-1])
                            
                    time.sleep(1)
                    try:
                        input_element.send_keys(Keys.TAB)
                    except: pass
                except Exception as e:
                    self.update_status(f"Dropdown UI click failed: {e}")
                    
            # Agar max retries ke baad bhi set na ho
            self.update_status(f"Action Required: Please set '{target_value}' manually.")
            self.pause_automation()
            while getattr(self, 'is_paused', False):
                self.sync_browser_controls(f"⏸️ Set '{target_value}' manually & click Play")
                time.sleep(1)
                # --- FIX: Browser Play button se resume karo ---
                try:
                    browser_state = self.driver.execute_script("return window.hiRiseAutomationState ? window.hiRiseAutomationState.action : sessionStorage.getItem('hiRiseState');")
                    if browser_state == 'running':
                        self.is_paused = False
                except:
                    pass
                if getattr(self, 'cancel_requested', False):
                    raise Exception("Automation stopped by user during manual intervention.")
            return True # Assumes user fixed it
            
        except Exception as e:
            self.update_status(f"Error in dropdown helper: {e}")
            return False

    def click_siebel_button(self, button_text):
        """
        Helper method to dynamically find and click Siebel buttons.
        Combined XPATH ka use kiya gaya hai taaki performance fast rahe aur delays na aayein.
        """
        try:
            # Sabhi locators ko ek saath check karne ke liye '|' (OR) ka use
            combined_xpath = (
                f"//button[contains(normalize-space(text()),'{button_text}')] | "
                f"//span[contains(normalize-space(text()),'{button_text}')]/parent::button | "
                f"//*[@title='{button_text}'] | "
                f"//*[contains(@aria-label,'{button_text}')]"
            )
            element = self.wait.until(EC.element_to_be_clickable((By.XPATH, combined_xpath)))
            self.driver.execute_script("arguments[0].click();", element)
            return True
        except Exception as e:
            raise Exception(f"Failed to find or click button: '{button_text}'")

    def create_enquiry(self):
        self.update_status("Starting Create Enquiry...")
        if self.driver is None:
            self.error_occurred.emit("Error", "Please Login first!")
            return

        try:
            # Navigation Logic Here
            self.update_status("Enquiry Page Opened")

        except Exception as e:
            pass

    def process_stock_transfer_queue(self, df, file_path=None, branch_name=None, start_index=0):
        conn = None
        try:
            # 1. Identify Columns
            frame_col = next((col for col in df.columns if "frame" in str(col).lower()), None)
            engine_col = next((col for col in df.columns if "engine" in str(col).lower()), None)
            
            if not frame_col or not engine_col:
                self.error_occurred.emit("Column Missing", "Excel file must contain 'Frame No' and 'Engine No' columns.")
                return

            conn = self.get_db_connection()
            cursor = conn.cursor()

            # 2. Enrich & Group Data (DB se details लेना aur Group banana)
            total_rows = len(df)
            self.update_status(f"Analyzing {total_rows} vehicles for grouping...")
            
            # Key: (Category, ModelName, Variant, MTOC, Description) -> Value: Count
            grouped_data = {}
            processed_count = 0
            
            for index, row in df.iterrows():
                frame_no = str(row[frame_col]).strip()
                if frame_no.endswith('.0'): frame_no = frame_no[:-2] # Remove decimal if any
                
                engine_no = str(row[engine_col]).strip()
                if engine_no.endswith('.0'): engine_no = engine_no[:-2]
                
                if not frame_no or frame_no.lower() == 'nan': continue

                # Fetch details from DB
                cursor.execute("SELECT ModelCategory, ModelName, ModelVariant, MTOC, DescriptionName, PhysicalStatus, VehicleStatus FROM VehicleStock WHERE FrameNo = %s AND EngineNo = %s", (frame_no, engine_no))
                db_row = cursor.fetchone()
                
                if not db_row:
                    # Fallback: Try searching only with Frame No
                    cursor.execute("SELECT ModelCategory, ModelName, ModelVariant, MTOC, DescriptionName, PhysicalStatus, VehicleStatus FROM VehicleStock WHERE FrameNo = %s", (frame_no,))
                    db_row = cursor.fetchone()
                
                if db_row:
                    phys_status = str(db_row[5]).strip()
                    veh_status = str(db_row[6]).strip()
                    
                    if phys_status.upper() != "RECEIVED-OK" or veh_status.upper() != "AVAILABLE":
                        self.error_occurred.emit("Software Error", f"Transfer Cancelled for Frame No: {frame_no}\n\nPhysical Status: '{phys_status}' (Expected: 'Received-OK')\nVehicle Status: '{veh_status}' (Expected: 'Available')\n\nPhysical Status must be 'Received-OK' and Vehicle Status must be 'Available' to process Stock Transfer.")
                        return
                        
                    # Create a unique key for grouping
                    # Key structure: (Category, ModelName, Variant, MTOC, Description)
                    key = (db_row[0], db_row[1], db_row[2], db_row[3], db_row[4])
                    
                    if key in grouped_data:
                        grouped_data[key].append(frame_no)
                    else:
                        grouped_data[key] = [frame_no]
                    processed_count += 1
                else:
                    self.warning_occurred.emit("Stock Not Found", f"Skipping Frame {frame_no}: Not found in DB.")

            if not grouped_data:
                self.update_status("No valid data found to process.")
                return

            self.update_status(f"Consolidated into {len(grouped_data)} unique line items. Starting entry...")

            # 3. Process Groups on Website
            ui_row_num = 1
            for i, (key, frames) in enumerate(grouped_data.items()):
                # --- Sync Browser Controls ---
                status_msg = f"Stock Transfer: Item {i+1} of {len(grouped_data)}"
                self.sync_browser_controls(status_msg)
                
                if getattr(self, 'cancel_requested', False):
                    self.update_status("Stock Transfer cancelled by user. 🛑")
                    self.cancel_requested = False
                    break
                    
                while getattr(self, 'is_paused', False):
                    self.sync_browser_controls(f"⏸️ Paused - {status_msg}")
                    time.sleep(1)
                    # --- FIX: Browser Play button se resume karo ---
                    try:
                        browser_state = self.driver.execute_script("return window.hiRiseAutomationState ? window.hiRiseAutomationState.action : sessionStorage.getItem('hiRiseState');")
                        if browser_state == 'running':
                            self.is_paused = False
                    except:
                        pass
                    if getattr(self, 'cancel_requested', False):
                        break
                        
                if getattr(self, 'cancel_requested', False):
                    break
                    
                qty = len(frames)
                # --- Resume Logic: Skip items already processed ---
                if i < start_index:
                    continue 
                
                # Save current state (In case crash happens)
                if file_path and branch_name:
                    self.save_resume_state(file_path, branch_name, i)
                
                cat, model, variant, mtoc, db_desc = key
                
                self.update_status(f"Entry {i+1}/{len(grouped_data)}: {mtoc} (Qty: {qty})")
                
                try:
                    # Check for alerts before processing next row to prevent driver crashes
                    try:
                        alert = self.driver.switch_to.alert
                        alert.accept()
                        time.sleep(1)
                    except:
                        pass

                    # A. Click New
                    self.click_siebel_button("Line Items List:New")
                    time.sleep(3) # Wait to allow Siebel DOM to stabilize

                    # B. Determine row_num dynamically (Siebel highlights the active row)
                    row_num = None
                    try:
                        active_trs = self.driver.find_elements(By.XPATH, "//tr[contains(@class, 'ui-state-highlight')]")
                        for tr in active_trs:
                            tr_id = tr.get_attribute("id")
                            if tr_id and tr_id.isdigit():
                                row_num = str(tr_id)
                                break
                    except:
                        pass
                        
                    if not row_num:
                        row_num = str(ui_row_num)

                    # C. Fill Category
                    lob_input = self.wait.until(EC.element_to_be_clickable((By.ID, f"{row_num}_TMI_LOB")))
                    lob_input.clear(); lob_input.send_keys(cat); lob_input.send_keys(Keys.TAB)
                    time.sleep(1)

                    # D. Fill Model Name
                    model_name_input = self.wait.until(EC.element_to_be_clickable((By.ID, f"{row_num}_Parent_Product_Line")))
                    model_name_input.clear(); model_name_input.send_keys(model); model_name_input.send_keys(Keys.TAB)
                    time.sleep(1)

                    # E. Fill Variant
                    model_variant_input = self.wait.until(EC.element_to_be_clickable((By.ID, f"{row_num}_TMI_Product_Line")))
                    model_variant_input.clear(); model_variant_input.send_keys(variant); model_variant_input.send_keys(Keys.TAB)
                    time.sleep(1)

                    # F. Fill MTOC
                    product_input = self.wait.until(EC.element_to_be_clickable((By.ID, f"{row_num}_Product")))
                    product_input.click() # Focus ensure karein
                    product_input.clear()
                    product_input.send_keys(mtoc)
                    product_input.send_keys(Keys.TAB) # Move to Description

                    # G. Verify Description
                    try:
                        # Product Description field ko focus me laane ke liye pehle click/tab karein
                        desc_input = self.wait.until(EC.presence_of_element_located((By.ID, f"{row_num}_Product_Description")))
                        
                        # Wait for the auto-fill to happen via AJAX (Try for 5 seconds)
                        live_desc = ""
                        for _ in range(10): 
                            # Readonly input fields usually store text in 'value' or 'title'
                            live_desc = desc_input.get_attribute("value")
                            if not live_desc:
                                live_desc = desc_input.get_attribute("title")
                            if not live_desc:
                                live_desc = self.driver.execute_script("return arguments[0].value;", desc_input)
                            
                            if live_desc and str(live_desc).strip():
                                break
                            time.sleep(0.5)
                            
                        live_desc = str(live_desc).strip()
                        
                        # Match with database description (db_desc)
                        if live_desc.upper() == str(db_desc).strip().upper():
                            self.update_status(f"Description Verified: {live_desc}")
                        else:
                            # Alert via signal to avoid freezing the background thread
                            self.warning_occurred.emit(
                                "Description Mismatch", 
                                f"MTOC: {mtoc}\n\nAuto-filled on Portal:\n'{live_desc}'\n\nFound in Database:\n'{db_desc}'"
                            )
                            # Agar aap chahte hain ki galat description aaye to row skip ho jaye, to is 'continue' ka use karein:
                            # continue 
                        
                        # Move to next field
                        desc_input.send_keys(Keys.TAB)
                        time.sleep(1)
                    except Exception as e:
                        self.update_status(f"Description verification skipped/error: {e}")

                    # H. Fill Quantity
                    self.update_status("Entering Quantity...")
                    qty_input = self.wait.until(EC.element_to_be_clickable((By.ID, f"{row_num}_Quantity_Requested")))
                    qty_input.click()
                    qty_input.clear()
                    qty_input.send_keys(str(qty))
                    
                    # --- CRITICAL FIX: Commit the quantity to prevent driver crash on next row ---
                    qty_input.send_keys(Keys.TAB)
                    time.sleep(1.5)
                    
                    try:
                        qty_input.send_keys(Keys.CONTROL, 's') # Ctrl+S to save record
                        time.sleep(1.5)
                    except:
                        pass
                        
                    ui_row_num += 1
                    
                except Exception as e:
                    err_str = str(e)
                    # Agar Browser Crash ho gaya ho to process rok dein
                    if "unresolved backtrace" in err_str or "invalid session" in err_str.lower() or "disconnected" in err_str.lower():
                        self.error_occurred.emit("Critical Error", f"Browser Driver Crashed during {mtoc}.\nProcess stopped.\nPlease restart the browser and try again.\n\nError: {err_str[:100]}...")
                        break
                    
                    self.error_occurred.emit("Automation Error", f"Error processing {mtoc}:\n{e}")
                    # Item skip karke next par jaane ki koshish karein (return na karein)
                    continue
            
            # --- POST ENTRY ACTIONS (Get Price All & Vehicle Allotment) ---
            self.update_status("All items entered. Fetching Prices...")
            try:
                # 1. Click 'Get Price All' button
                self.click_siebel_button("Line Items List:Get Price All")
                time.sleep(2) # Wait for prices to load properly
                
                # Check for any popup alert after Get Price All (optional safety)
                try:
                    WebDriverWait(self.driver, 2).until(EC.alert_is_present())
                    alert = self.driver.switch_to.alert
                    alert.accept()
                    time.sleep(1)
                except:
                    pass

                # 2. Click 'Vehicle Allotment' button
                self.update_status("Opening Vehicle Allotment Page...")
                self.click_siebel_button("Line Items List:Vehicle Allotment")
                time.sleep(5) # Wait for the allotment page to load

                # --- 3. ALLOCATE FRAMES ---
                self.update_status("Starting Vehicle Allotment...")
                
                for i, (key, frames) in enumerate(grouped_data.items()):
                    mtoc = key[3]
                    self.update_status(f"Alloting Frames for MTOC: {mtoc} ({len(frames)} vehicles)")
                    
                    try:
                        # 3A. Select the correct MTOC row in Upper Applet
                        top_row_cell = self.wait.until(EC.element_to_be_clickable((By.XPATH, f"//td[@title='{mtoc}' and contains(@id, 'Part_Number')]")))
                        self.driver.execute_script("arguments[0].click();", top_row_cell)
                        time.sleep(2)
                        
                        # --- Verify Quantity from UI ---
                        try:
                            # Jis row me MTOC click kiya hai, uski id nikalkar uski Quantity check karein
                            row_tr = top_row_cell.find_element(By.XPATH, "./parent::tr")
                            row_id = row_tr.get_attribute("id")
                            qty_cell = self.driver.find_element(By.ID, f"{row_id}_s_1_l_Quantity")
                            ui_qty = qty_cell.get_attribute("title").strip()
                            self.update_status(f"Verified MTOC {mtoc} - Portal Qty: {ui_qty} | Our Allotment Qty: {len(frames)}")
                        except Exception as e:
                            pass # Agar ui read me issue aye toh skip karke aage allotment kare
                        
                        # 3B. Add each frame in the Lower Applet
                        for frame_no in frames:
                            # Click 'New' Button in Vehicles List
                            self.click_siebel_button("Vehicles List:New")
                            time.sleep(2)
                            
                            # Find 'Frame #' input field and send data
                            frame_input = self.wait.until(EC.element_to_be_clickable((By.NAME, "Serial_Number")))
                            frame_input.clear()
                            frame_input.send_keys(frame_no)
                            
                            # Commit frame number
                            frame_input.send_keys(Keys.TAB)
                            time.sleep(1.5)
                            
                            try:
                                frame_input.send_keys(Keys.CONTROL, 's')
                                time.sleep(1.5)
                            except:
                                pass
                    except Exception as e:
                        self.warning_occurred.emit("Allotment Error", f"Failed to allocate frames for {mtoc}.\nError: {e}")
                        
                # --- 4. FINALIZE TRANSFER (Process Shipment) ---
                self.update_status("All frames allocated. Returning to main screen...")
                self.driver.back() # Chrome Back Button
                time.sleep(5) # Wait for main page to reload completely
                
                try:
                    # Check Authorization Checkbox
                    self.update_status("Checking Authorization Checkbox...")
                    auth_checkbox = self.wait.until(EC.presence_of_element_located((By.NAME, "s_3_1_1_0")))
                    if not auth_checkbox.is_selected():
                        self.driver.execute_script("arguments[0].click();", auth_checkbox)
                    time.sleep(1)
                    
                    # Click Process Shipment Button
                    self.update_status("Clicking Process Shipment...")
                    self.click_siebel_button("Intra Dealer Stock Transfer Order Form:Process Shipment")
                    time.sleep(3)
                    self.update_status("Process Shipment Clicked Successfully.")
                    
                    # --- Verify Status is 'Shipped' ---
                    self.update_status("Verifying Order Status...")
                    status_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_3_1_9_0")))
                    
                    order_status = ""
                    for _ in range(5): # Wait for up to 5 seconds for portal to update status
                        order_status = status_input.get_attribute("value")
                        if not order_status: 
                            order_status = self.driver.execute_script("return arguments[0].value;", status_input)
                        
                        if order_status and "SHIPPED" in str(order_status).upper():
                            break
                        time.sleep(1)
                        
                    order_status = str(order_status).strip()
                    
                    if "SHIPPED" in order_status.upper():
                        self.update_status("Verification OK: Status is 'Shipped'.")
                        
                        # Read Destination Inventory Location
                        dest_loc_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_3_1_5_0")))
                        dest_loc = dest_loc_input.get_attribute("value")
                        if not dest_loc: 
                            dest_loc = self.driver.execute_script("return arguments[0].value;", dest_loc_input)
                        dest_loc = str(dest_loc).strip()
                        
                        # Read Order Number
                        order_num_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_3_1_8_0")))
                        order_num = order_num_input.get_attribute("value")
                        if not order_num:
                            order_num = self.driver.execute_script("return arguments[0].value;", order_num_input)
                        order_num = str(order_num).strip()
                        
                        # Read Date Of Order Placement
                        try:
                            date_placement_cell = self.wait.until(EC.presence_of_element_located((By.XPATH, "//td[contains(@id, '_s_2_l_Order_Date') or @aria-roledescription='Date Of Order Placement']")))
                            date_of_placement = date_placement_cell.get_attribute("title")
                            if not date_of_placement:
                                date_of_placement = date_placement_cell.text
                            date_of_placement = str(date_of_placement).strip()
                        except Exception as e:
                            self.update_status(f"Warning: Could not read Date Of Order Placement: {e}")
                            date_of_placement = ""
                            
                        # Read Process Shipment Date
                        try:
                            # 1. Verify Column Header Title
                            header_title_elem = self.wait.until(EC.presence_of_element_located((
                                By.XPATH, "//div[@id='jqgh_s_2_l_HMSI_Process_Shmt_Dt' or contains(@id, 'HMSI_Process_Shmt_Dt')]"
                            )))
                            header_text = header_title_elem.text
                            if not header_text:
                                header_text = self.driver.execute_script("return arguments[0].innerText || arguments[0].textContent;", header_title_elem)
                            header_text = str(header_text).strip()

                            if "Process Shipment Date" in header_text:
                                self.update_status("Verified column header: 'Process Shipment Date'. Reading cell value...")
                            else:
                                self.update_status(f"Notice: Header text is '{header_text}' (continuing to cell)...")

                            # 2. Read Date & Time from Grid Cell
                            process_cell = self.wait.until(EC.presence_of_element_located((
                                By.XPATH, "//td[contains(@id, '_s_2_l_HMSI_Process_Shmt_Dt') or @aria-roledescription='Process Shipment Date']"
                            )))
                            process_shipment_date = process_cell.get_attribute("title")
                            if not process_shipment_date:
                                process_shipment_date = process_cell.text
                            if not process_shipment_date:
                                process_shipment_date = self.driver.execute_script("return arguments[0].innerText || arguments[0].textContent || arguments[0].title;", process_cell)
                            process_shipment_date = str(process_shipment_date).strip()
                            self.update_status(f"Process Shipment Date read successfully: '{process_shipment_date}'")
                        except Exception as e:
                            self.update_status(f"Warning: Could not read Process Shipment Date: {e}")
                            process_shipment_date = ""
                            
                        # Read Order Type
                        try:
                            order_type_cell = self.wait.until(EC.presence_of_element_located((By.XPATH, "//td[contains(@id, '_s_2_l_Order_Type') or @aria-roledescription='Order Type']")))
                            order_type = order_type_cell.get_attribute("title")
                            if not order_type:
                                order_type = order_type_cell.text
                            order_type = str(order_type).strip()
                        except Exception as e:
                            self.update_status(f"Warning: Could not read Order Type: {e}")
                            order_type = ""
                        
                        if dest_loc:
                            # Update Database for all transferred frames
                            self.update_status(f"Updating Inventory Location, Network details & Order Number '{order_num}' in Database...")
                            all_frames = []
                            for frames_list in grouped_data.values():
                                all_frames.extend(frames_list)
                            
                            if all_frames:
                                dest_branch_code = ""
                                if branch_name:
                                    cursor.execute("SELECT BranchCode FROM Branches WHERE BranchName = %s", (branch_name,))
                                    b_row = cursor.fetchone()
                                    if b_row:
                                        dest_branch_code = b_row[0]
                                        
                                placeholders = ', '.join(['%s'] * len(all_frames))
                                update_query = f"UPDATE VehicleStock SET InventoryLocation = %s, NetworkCode = %s, NetworkType = %s, TransferOrderNo = %s, OrderStatus = %s, DateOfOrderPlacement = %s, ProcessShipmentDate = %s, OrderType = %s, SystemTransferDate = CURRENT_DATE(), TransferredBy = %s WHERE FrameNo IN ({placeholders})"
                                params = [dest_loc, dest_branch_code, "Branch", order_num, order_status, date_of_placement, process_shipment_date, order_type, self.username] + all_frames
                                cursor.execute(update_query, tuple(params))
                                conn.commit()
                        else:
                            self.warning_occurred.emit("Location Missing", "Could not read 'Destination Inventory Location'. Database not updated.")
                    else:
                        self.warning_occurred.emit("Transfer Incomplete", f"Transfer submitted but status is '{order_status}' (Expected: 'Shipped').")
                except Exception as e:
                    self.warning_occurred.emit("Finalization Error", f"Failed during Process Shipment:\n{e}")

            except Exception as e:
                self.warning_occurred.emit("Post-Entry Action Failed", f"Could not complete post-entry actions.\nError: {e}")

            self.info_occurred.emit("Success", f"Stock Transfer Entry Completed for {processed_count} vehicles.")
            self.update_status("Stock Transfer Completed.")
            
            # Clean up resume file on success
            self.clear_resume_state()
            
        except Exception as e:
            self.update_status(f"Error during processing: {e}")
            self.error_occurred.emit("Processing Error", str(e))
        finally:
            if conn: conn.close()

    def start_transfer_sequence(self, df, branch_name, file_path=None, start_index=0):
        if self.is_task_running:
            self.warning_occurred.emit("System Busy", "एक ऑटोमेशन टास्क पहले से चल रहा है। कृपया उसके खत्म होने का इंतज़ार करें।")
            return
            
        def wrapper():
            self.is_task_running = True
            with self.automation_lock:
                try:
                    self.run_transfer_logic(df, branch_name, file_path, start_index)
                finally:
                    self.is_task_running = False
                    
        threading.Thread(target=wrapper, daemon=True).start()

    def run_transfer_logic(self, df, branch_name, file_path=None, start_index=0):
        # --- Safety Check: Verify if Browser is still open ---
        if self.driver is not None:
            try:
                self.driver.title # Check if window is responsive
            except:
                self.update_status("Browser closed unexpectedly. Re-launching...")
                self.driver = None

        if self.driver is None:
            self.error_occurred.emit("Login Required", "Login not detected. Please login first via 'Utility > HI-RISE Id's'.")
            self.update_status("Task Aborted: Login required.")
            return
            
        self.reset_browser_state() # नया काम शुरू होने से पहले पुराना स्टेट हटा दें
        
        # Fetch Destination Branch Code (Target Branch ka Code DB se lena)
        dest_branch_code = ""
        try:
            conn = self.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT BranchCode FROM Branches WHERE BranchName = %s", (branch_name,))
            row = cursor.fetchone()
            conn.close()
            if row:
                dest_branch_code = row[0]
            else:
                self.error_occurred.emit("Error", f"Branch Code not found for '{branch_name}'")
                return
        except Exception as e:
            self.error_occurred.emit("Database Error", str(e))
            return

        # --- Position Check Logic ---
        try:
            self.update_status("Checking Active Position...")
            target_pos = "HMSI-Sal-W-GJ-GJ010001-Ahemdabad-DSM"
            change_needed = True
            try:
                pos_element = self.wait.until(EC.visibility_of_element_located((By.ID, "spnPosition")))
                current_pos_text = pos_element.text
                if target_pos in current_pos_text:
                    self.update_status("Position for Stock Transfer (LALDARWAJA) is already active. Skipping change.")
                    change_needed = False
                else:
                    self.update_status("Current position is not LALDARWAJA. Changing...")
            except Exception:
                self.update_status("Could not verify current position. Proceeding with change...")

            if change_needed:
                self.update_status("Changing Position to LALDARWAJA for Stock Transfer...")
                try:
                    self.driver.switch_to.alert.accept()
                except:
                    pass
                # 1. Click Tools
                tools_btn = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//a[contains(@class, 'ui-menubar-link') and .//span[contains(text(), 'Tools')]] | //span[contains(text(), 'Tools')]/parent::a")))
                try:
                    tools_btn.click()
                except:
                    self.driver.execute_script("arguments[0].click();", tools_btn)
                time.sleep(1.5)
                
                # 2. Click User Preferences
                user_pref_btn = self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(., 'User Preferences')]")))
                try:
                    user_pref_btn.click()
                except:
                    self.driver.execute_script("arguments[0].click();", user_pref_btn)
                time.sleep(3)
                
                # 3. Click Change Position
                change_pos_btn = self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(., 'Change Position')]")))
                self.driver.execute_script("arguments[0].click();", change_pos_btn)
                time.sleep(3)
                
                # 4. Wait for grid and Select Target Position
                self.update_status("Verifying Position list loaded...")
                self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_1_l_Position' and contains(., 'Position')]")))
                time.sleep(1)
                self.update_status(f"Selecting Position: {target_pos}...")
                target_cell = self.wait.until(EC.element_to_be_clickable((By.XPATH, f"//td[@title='{target_pos}' and @aria-roledescription='Position']")))
                self.driver.execute_script("arguments[0].click();", target_cell)
                time.sleep(1)
                
                # 5. Apply Change Position
                self.update_status("Clicking 'Change Position' button to apply...")
                apply_pos_btn = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//button[@title='Change Position List:Change Position']")))
                self.driver.execute_script("arguments[0].click();", apply_pos_btn)
                time.sleep(5) # Wait for page reload

                # 6. Verify Position Changed Successfully
                self.update_status("Verifying if position changed successfully...")
                try:
                    self.wait.until(EC.text_to_be_present_in_element((By.ID, "spnPosition"), target_pos))
                    self.update_status(f"Position successfully changed to: {target_pos}")
                except Exception as e:
                    raise Exception(f"Failed to verify Position change to LALDARWAJA. Active Position did not match {target_pos}.")
        except Exception as e:
            self.update_status(f"Position Check Warning: {e}")

        self.update_status(f"Navigating to Stock Transfer - {branch_name}...")
        
        try:
            # 1. Click Orders Tab (Screen Tab uses sctrl)
            orders_tab = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(., 'Orders') and contains(@href, 'sctrl')]")))
            try:
                orders_tab.click()
            except Exception:
                self.driver.execute_script("arguments[0].click();", orders_tab)
            time.sleep(2)

            # 2. Click Intra Dealer Stock Transfer Shipping (Second Level View Tab)
            self.update_status("Opening Intra Dealer Stock Transfer...")
            intra_xpath = (
                "//a[contains(@class, 'ui-tabs-anchor') and contains(., 'Intra Dealer Stock Transfer Shipping')] | "
                "//a[@data-tabindex='tabView2' and contains(., 'Intra Dealer Stock Transfer Shipping')] | "
                "//a[contains(., 'Intra Dealer Stock Transfer Shipping')]"
            )
            intra_link = self.wait.until(EC.presence_of_element_located((By.XPATH, intra_xpath)))
            self.driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", intra_link)
            time.sleep(0.5)
            try:
                intra_link.click()
            except Exception:
                self.driver.execute_script("arguments[0].click();", intra_link)
            time.sleep(2)

            # 3. Click New Button
            self.update_status("Clicking New Button...")
            try:
                new_btn = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//button[contains(., 'New')] | //span[text()='New'] | //*[@title='New']")))
                self.driver.execute_script("arguments[0].click();", new_btn)
            except Exception:
                self.click_siebel_button("New")
            time.sleep(2)

            # --- Fill Source & Destination Inventory Location ---
            self.update_status("Entering Source Location (GJ010001)...")
            src_loc = self.wait.until(EC.element_to_be_clickable((By.NAME, "Source_Inventory_Location")))
            src_loc.clear()
            src_loc.send_keys("GJ010001")
            src_loc.send_keys(Keys.TAB)
            time.sleep(2) # Wait for field update

            self.update_status(f"Entering Destination Location ({dest_branch_code})...")
            dest_loc = self.wait.until(EC.element_to_be_clickable((By.NAME, "Destination_Inventory_Location")))
            dest_loc.clear()
            dest_loc.send_keys(dest_branch_code)
            dest_loc.send_keys(Keys.TAB)
            time.sleep(2) # Wait for field update

        except Exception as e:
            if "invalid session id" in str(e).lower():
                self.update_status("Error: Browser closed. Please restart the process.")
            else:
                self.update_status(f"Navigation Error: {e}")
            return
        
        self.process_stock_transfer_queue(df, file_path, branch_name, start_index)

    def handle_branch_stock_transfer(self, branch_name):
        # --- Rule 1: Check Login First ---
        # Transfer shuru karne se pehle hi check karein ki user logged in hai ya nahi
        is_logged_in = False
        if self.driver is not None:
            try:
                self.driver.title # Check if browser is responsive
                is_logged_in = True
            except:
                self.driver = None
        
        if not is_logged_in:
            self.error_occurred.emit("Login Required", "Login not detected. Please login first via 'Utility > HI-RISE Id's'.")
            return

        if not self.current_branch:
            self.error_occurred.emit("Error", "Please select a branch first.")
            return

        # Ab LALDARWAJA select hona zaruri hai
        if self.current_branch['name'].strip().upper() != "LALDARWAJA":
            self.error_occurred.emit("Wrong Branch Selected", "Stock Transfer is allowed only from 'LALDARWAJA' branch.\n\nPlease select 'LALDARWAJA' in 'File > Change/Select Branch'.")
            return

        self.update_status(f"Starting Stock Transfer to {branch_name}...")
        if pd is None:
            self.error_occurred.emit("Library Missing", "Please install pandas: pip install pandas openpyxl")
            return

        try:
            file_path, _ = QFileDialog.getOpenFileName(None, "Select Stock Transfer Excel", "", "Excel Files (*.xlsx *.xls)")
            
            if not file_path:
                self.update_status("File selection cancelled.")
                return

            df = pd.read_excel(file_path)
            
            # Fix: Clean Column Headers (e.g. "PartNo " -> "PartNo")
            df.columns = df.columns.str.strip()
            
            # Fix: Clean Data (Remove .0 from numbers, Strip spaces from strings)
            def clean_excel_data(x):
                if x is None or pd.isna(x):
                    return ""
                
                s_val = str(x).strip()
                if s_val.endswith(".0"):
                    return s_val[:-2]
                
                if isinstance(x, str):
                    return x.strip()
                return x

            # Fix: Remove whitespace from all string cells (Excel Copy Issue)
            try:
                df = df.map(clean_excel_data)
            except AttributeError:
                df = df.applymap(clean_excel_data)
            
            # --- Filtering Logic (Column B Check) ---
            if len(df.columns) < 2:
                self.error_occurred.emit("Format Error", "Excel file must have at least 2 columns (Sr.No, Branch, ...)")
                return
            
            branch_col_name = df.columns[1]
            
            filtered_df = df[df[branch_col_name].astype(str).str.strip().str.lower() == branch_name.lower()]
            
            if filtered_df.empty:
                self.warning_occurred.emit("No Data Found", f"No data found for branch '{branch_name}' in Excel.\n(Checked Column: '{branch_col_name}')")
                self.update_status("No matching data found in Excel.")
                return

            self.update_status(f"Found {len(filtered_df)} items for {branch_name}. Verifying...")
            
            # --- Check for Resume State ---
            start_idx = 0
            state = self.get_resume_state()
            # Agar same file aur same branch ka koi adhura kaam bacha hai
            if state and state.get('file') == file_path and state.get('branch') == branch_name:
                last_idx = state.get('index', 0)
                reply = QMessageBox.question(None, "Resume Transfer?", 
                                             f"Previous transfer stopped at item number {last_idx + 1}.\n\nDo you want to resume from there?",
                                             QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                if reply == QMessageBox.StandardButton.Yes:
                    start_idx = last_idx
            
            self.ask_verification.emit(filtered_df, lambda d: self.start_transfer_sequence(d, branch_name, file_path, start_idx), False)

        except Exception as e:
            self.error_occurred.emit("Error", f"Failed to process Excel:\n{str(e)}")
            self.update_status("Error in Excel Import")

    def perform_stock_transfer_odhav(self):
        self.handle_branch_stock_transfer("Odhav")

    def perform_stock_transfer_naroda(self):
        self.handle_branch_stock_transfer("Naroda")

    def perform_stock_transfer_bapunagar(self):
        self.handle_branch_stock_transfer("Bapunagar")

    def perform_stock_transfer_paldi(self):
        self.handle_branch_stock_transfer("Paldi")

    def perform_stock_transfer_saraspur(self):
        self.handle_branch_stock_transfer("Saraspur")

    def perform_stock_transfer_master_honda(self):
        self.handle_branch_stock_transfer("Master Honda")

    def create_invoice(self):
        self.update_status("Starting Create Invoice...")
        if self.driver is None:
            self.error_occurred.emit("Error", "Please Login first!")
            return
        try:
            self.update_status("Invoice Page Opened")
        except Exception as e:
            pass

    def create_invoice_single(self):
        self.update_status("Starting Create Invoice With Single ID...")
        
        # --- 1. Check Login Status ---
        if self.driver is None:
            self.error_occurred.emit("Login Required", "Please login first via 'Utility > HI-RISE Id's'.")
            self.update_status("Task Aborted: Login required.")
            return

        # --- 2. Check Branch Selection ---
        if not self.current_branch:
            self.error_occurred.emit("Error", "Please select a branch first in 'File > Change/Select Branch'.")
            return

        # Ensure LALDARWAJA is selected
        if self.current_branch['name'].strip().upper() != "LALDARWAJA":
            self.error_occurred.emit("Wrong Branch Selected", "Invoice generation via Single ID requires 'LALDARWAJA' branch to be selected.")
            return

        # --- 3. Open Excel File ---
        if pd is None:
            self.error_occurred.emit("Library Missing", "Please install pandas: pip install pandas openpyxl")
            return
            
        try:
            file_path, _ = QFileDialog.getOpenFileName(None, "Select Invoice Excel", "", "Excel Files (*.xlsx *.xls)")
            
            if not file_path:
                self.update_status("File selection cancelled.")
                return

            self.update_status("Reading Excel file...")
            df = pd.read_excel(file_path)
            
            # Clean Headers
            df.columns = df.columns.str.strip()
            
            # Clean Data (Remove decimals from numbers, strip strings)
            def clean_excel_data(x):
                if x is None or pd.isna(x):
                    return ""
                s_val = str(x).strip()
                if s_val.endswith(".0"):
                    return s_val[:-2]
                return s_val

            try:
                df = df.map(clean_excel_data) # For newer pandas
            except AttributeError:
                df = df.applymap(clean_excel_data) # For older pandas
            
            if df.empty:
                self.error_occurred.emit("Data Error", "The selected Excel file is empty.")
                return

            self.update_status(f"Found {len(df)} records. Opening verification window...")
            
            # --- 4. Open Verification Dialog ---
            self.ask_verification.emit(df, lambda d: self.start_single_invoice_sequence(d, file_path), True)

        except Exception as e:
            self.error_occurred.emit("Excel Error", f"Failed to process Excel file:\n{str(e)}")
            self.update_status("Error in Excel Import.")

    def start_single_invoice_sequence(self, df, file_path=None):
        if self.is_task_running:
            self.warning_occurred.emit("System Busy", "एक ऑटोमेशन टास्क पहले से चल रहा है। कृपया उसके खत्म होने का इंतज़ार करें।")
            return
            
        def wrapper():
            self.is_task_running = True
            with self.automation_lock:
                try:
                    self.run_single_invoice_logic(df, file_path)
                finally:
                    self.is_task_running = False
                    
        threading.Thread(target=wrapper, daemon=True).start()

    def process_enquiry_to_booking(self, df, index, row, file_path, target_mtoc, target_desc, target_variant, frame_no, cursor):
        """Executes Exchange, Test Ride, FollowUp, Scheme, Quotes, and Booking for an open Enquiry."""
        # --- SET EXCHANGE FLAG ---
        self.update_status("Verifying Exchange Flag...")
        try:
            exch_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_1_1_34_0")))
            current_exch = exch_input.get_attribute("value")
            if not current_exch: current_exch = exch_input.get_attribute("title")
            if not current_exch: current_exch = self.driver.execute_script("return arguments[0].value;", exch_input)
            current_exch = str(current_exch).strip().upper() if current_exch else ""

            if current_exch in ["N", "Y"]:
                self.update_status(f"Exchange Flag is already '{current_exch}'. Skipping.")
            else:
                self.update_status("Setting Exchange Flag to 'N'...")
                exch_input.click()
                time.sleep(0.2)

                exch_icon = self.wait.until(EC.element_to_be_clickable((By.ID, "s_1_1_34_0_icon")))
                self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", exch_icon)
                time.sleep(0.2)
                try:
                    exch_icon.click()
                except:
                    self.driver.execute_script("arguments[0].click();", exch_icon)
                time.sleep(0.8)

                try:
                    n_opt = self.driver.find_element(By.XPATH, "//ul[contains(@class, 'ui-autocomplete') and contains(@style, 'display: block')]//div[text()='N']")
                    try: n_opt.click()
                    except: self.driver.execute_script("arguments[0].click();", n_opt)
                except:
                    n_opts = self.driver.find_elements(By.XPATH, "//div[contains(@class, 'ui-menu-item-wrapper') and text()='N']")
                    if n_opts:
                        try: n_opts[-1].click()
                        except: self.driver.execute_script("arguments[0].click();", n_opts[-1])

                time.sleep(0.5)
                try: exch_input.send_keys(Keys.TAB)
                except: pass
                time.sleep(0.5)
        except Exception as e:
            self.update_status(f"Warning: Could not set Exchange Flag: {e}")

        # --- SET TEST RIDE DATE & FLAG ---
        self.update_status("Verifying Test Ride Date and Flag...")
        try:
            date_input = self.driver.find_element(By.NAME, "s_1_1_26_0")
            date_val = date_input.get_attribute("value")
            if not date_val: date_val = date_input.get_attribute("title")
            if not date_val: date_val = self.driver.execute_script("return arguments[0].value;", date_input)

            if date_val and str(date_val).strip():
                self.update_status(f"Test Ride Date is already set: {date_val}. Skipping.")
            else:
                self.update_status("Setting Test Ride Date...")
                for attempt in range(3):
                    cal_icon = self.wait.until(EC.element_to_be_clickable((By.ID, "s_1_1_26_0_icon")))
                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", cal_icon)
                    time.sleep(0.2)
                    try:
                        cal_icon.click()
                    except:
                        self.driver.execute_script("arguments[0].click();", cal_icon)
                    time.sleep(1)

                    try:
                        now_btn = self.driver.find_element(By.XPATH, "//button[@data-handler='today' and text()='Now']")
                        self.driver.execute_script("arguments[0].click();", now_btn)
                        time.sleep(0.5)
                    except: pass

                    try:
                        done_btn = self.driver.find_element(By.XPATH, "//button[@data-handler='hide' and text()='Done']")
                        self.driver.execute_script("arguments[0].click();", done_btn)
                        time.sleep(1)
                    except: pass

                    date_val = date_input.get_attribute("value")
                    if not date_val: date_val = date_input.get_attribute("title")
                    if not date_val: date_val = self.driver.execute_script("return arguments[0].value;", date_input)

                    if date_val and str(date_val).strip():
                        self.update_status(f"Test Ride Date set successfully: {date_val}")
                        break
                    else:
                        self.update_status("Test Ride Date not filled, retrying...")
                        time.sleep(1)

            # Check flag
            self.update_status("Checking Test Ride Flag...")
            test_flag = self.wait.until(EC.presence_of_element_located((By.NAME, "s_1_1_17_0")))
            is_checked = test_flag.is_selected() or test_flag.get_attribute("aria-checked") == "true" or test_flag.get_attribute("checked") == "true"
            if not is_checked:
                try: test_flag.click()
                except: self.driver.execute_script("arguments[0].click();", test_flag)
                time.sleep(0.5)

        except Exception as e:
            self.update_status(f"Warning: Could not set Test Ride Date/Flag: {e}")

        # --- SET FOLLOWUP DATE & FLAG ---
        self.update_status("Verifying FollowUp Date and Flag...")
        try:
            follow_input = self.driver.find_element(By.NAME, "s_1_1_49_0")
            follow_val = follow_input.get_attribute("value")
            if not follow_val: follow_val = follow_input.get_attribute("title")
            if not follow_val: follow_val = self.driver.execute_script("return arguments[0].value;", follow_input)

            if follow_val and str(follow_val).strip():
                self.update_status(f"FollowUp Date is already set: {follow_val}. Skipping.")
            else:
                self.update_status("Setting FollowUp Date...")
                for attempt in range(3):
                    cal_icon = self.wait.until(EC.element_to_be_clickable((By.ID, "s_1_1_49_0_icon")))
                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", cal_icon)
                    time.sleep(0.2)
                    try: cal_icon.click()
                    except: self.driver.execute_script("arguments[0].click();", cal_icon)
                    time.sleep(1)

                    try:
                        now_btn = self.driver.find_element(By.XPATH, "//button[@data-handler='today' and text()='Now']")
                        self.driver.execute_script("arguments[0].click();", now_btn)
                        time.sleep(0.5)
                    except: pass

                    try:
                        done_btn = self.driver.find_element(By.XPATH, "//button[@data-handler='hide' and text()='Done']")
                        self.driver.execute_script("arguments[0].click();", done_btn)
                        time.sleep(1)
                    except: pass

                    follow_val = follow_input.get_attribute("value")
                    if not follow_val: follow_val = follow_input.get_attribute("title")
                    if not follow_val: follow_val = self.driver.execute_script("return arguments[0].value;", follow_input)

                    if follow_val and str(follow_val).strip():
                        self.update_status(f"FollowUp Date set successfully: {follow_val}")
                        break
                    else:
                        self.update_status("FollowUp Date not filled, retrying...")
                        time.sleep(1)

            # Tick Flag and Tab
            self.update_status("Checking FollowUp Flag...")
            follow_flag = self.wait.until(EC.presence_of_element_located((By.NAME, "s_1_1_37_0")))
            if not (follow_flag.is_selected() or follow_flag.get_attribute("aria-checked") == "true" or follow_flag.get_attribute("checked") == "true"):
                try: follow_flag.click()
                except: self.driver.execute_script("arguments[0].click();", follow_flag)
                time.sleep(0.5)
            try: follow_flag.send_keys(Keys.TAB)
            except: pass
            time.sleep(0.5)
        except Exception as e:
            self.update_status(f"Warning: Could not set FollowUp Date/Flag: {e}")

        # --- NEW SCHEME LOGIC START ---
        self.update_status("Fetching Scheme from Database...")
        try:
            cursor.execute("SELECT SchemeName FROM HMSISchemes LIMIT 1")
            sch_row = cursor.fetchone()
            target_scheme = sch_row[0] if sch_row else ""

            # Show JS Popup for Yes/No in English
            self.driver.set_script_timeout(60)
            scheme_popup_js = """
            let callback = arguments[arguments.length - 1];
            let overlay = document.createElement('div');
            overlay.style.cssText = 'position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,0.6);z-index:9999999;display:flex;align-items:center;justify-content:center;';
            let box = document.createElement('div');
            box.style.cssText = 'background:white;padding:25px 30px;border-radius:8px;box-shadow:0 4px 15px rgba(0,0,0,0.3);text-align:center;font-family:Arial;min-width:380px;';
            let text = document.createElement('p');
            text.innerHTML = '<b style="font-size:18px;color:#2980b9;">Scheme Addition</b><br><br>Do you want to add a Scheme to this invoice?';
            text.style.cssText = 'font-size:15px;color:#333;margin-bottom:25px;line-height:1.5;';
            let btnYes = document.createElement('button');
            btnYes.innerText = 'Yes';
            btnYes.style.cssText = 'background:#27ae60;color:white;border:none;padding:10px 30px;margin-right:15px;border-radius:4px;cursor:pointer;font-size:14px;font-weight:bold;';
            let btnNo = document.createElement('button');
            btnNo.innerText = 'No';
            btnNo.style.cssText = 'background:#e74c3c;color:white;border:none;padding:10px 30px;border-radius:4px;cursor:pointer;font-size:14px;font-weight:bold;';
            btnYes.onclick = () => { document.body.removeChild(overlay); callback(true); };
            btnNo.onclick = () => { document.body.removeChild(overlay); callback(false); };
            box.appendChild(text); box.appendChild(btnYes); box.appendChild(btnNo); overlay.appendChild(box); document.body.appendChild(overlay);
            """
            add_scheme_choice = self.driver.execute_async_script(scheme_popup_js)

            if add_scheme_choice:
                if not target_scheme:
                    self.update_status("Warning: No scheme configured in HMSI Scheme master.")
                    self.driver.execute_script("alert('No scheme configured in HMSI Scheme master in the software.');")
                    try:
                        WebDriverWait(self.driver, 5).until(EC.alert_is_present())
                        self.driver.switch_to.alert.accept()
                    except: pass
                else:
                    self.update_status(f"Verifying if Scheme '{target_scheme}' is already added...")
                    scheme_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_1_1_38_0")))
                    curr_sch = scheme_input.get_attribute("value")
                    if not curr_sch: curr_sch = scheme_input.get_attribute("title")
                    if not curr_sch: curr_sch = self.driver.execute_script("return arguments[0].value;", scheme_input)
                    curr_sch = str(curr_sch).strip().upper() if curr_sch else ""

                    if target_scheme.upper() not in curr_sch:
                        self.update_status(f"Adding Scheme: {target_scheme}...")
                        sch_icon = self.wait.until(EC.element_to_be_clickable((By.ID, "s_1_1_38_0_icon")))
                        self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", sch_icon)
                        time.sleep(0.5)
                        self.driver.execute_script("arguments[0].click();", sch_icon)
                        time.sleep(3) # Wait for Campaign popup

                        # Verify available Name column
                        self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[contains(@id, 'jqgh_s_') and contains(@id, '_l_Name') and contains(., 'Name')]")))
                        time.sleep(1)

                        scheme_found = False
                        for _ in range(15):
                            try:
                                sch_cell = self.driver.find_element(By.XPATH, f"//td[@aria-roledescription='Name' and @title='{target_scheme}']")
                                self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", sch_cell)
                                time.sleep(0.2)
                                self.driver.execute_script("arguments[0].click();", sch_cell)
                                time.sleep(0.5)
                                scheme_found = True
                                break
                            except:
                                try:
                                    next_btn = self.driver.find_element(By.XPATH, "//span[contains(@class, 'ui-icon-seek-next')]")
                                    if "ui-state-disabled" in next_btn.get_attribute("class"): break
                                    self.driver.execute_script("arguments[0].click();", next_btn)
                                    time.sleep(1)
                                except: break

                        if scheme_found:
                            self.update_status("Clicking 'Add >' button...")
                            try:
                                add_btn = self.driver.find_element(By.XPATH, "//button[@name='s_3_1_110_0' or @title='Campaign List:Add >']")
                                self.driver.execute_script("arguments[0].click();", add_btn)
                            except:
                                add_btn = self.driver.find_element(By.XPATH, "//button[contains(@title, 'Add >')]")
                                self.driver.execute_script("arguments[0].click();", add_btn)
                            time.sleep(2)

                            self.update_status("Clicking 'OK' button...")
                            try:
                                ok_btn = self.driver.find_element(By.XPATH, "//button[@name='s_3_1_116_0' or @title='Campaign List:OK']")
                                self.driver.execute_script("arguments[0].click();", ok_btn)
                            except:
                                ok_btn = self.driver.find_element(By.XPATH, "//button[contains(@title, 'OK')]")
                                self.driver.execute_script("arguments[0].click();", ok_btn)
                            time.sleep(2)

                            # Verify added successfully in the main input box
                            scheme_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_1_1_38_0")))
                            final_val = scheme_input.get_attribute("value")
                            if not final_val: final_val = scheme_input.get_attribute("title")
                            if not final_val: final_val = self.driver.execute_script("return arguments[0].value;", scheme_input)

                            if final_val and target_scheme.upper() in str(final_val).upper():
                                self.update_status(f"Success! Scheme '{target_scheme}' added to Enquiry.")
                                scheme_input.send_keys(Keys.CONTROL, 's')
                                time.sleep(1)
                            else:
                                self.update_status(f"Warning: Scheme addition failed or name '{target_scheme}' not visible in input box.")
                        else:
                            self.update_status(f"Warning: Scheme '{target_scheme}' not found in the available Campaign List.")
                            try:
                                cancel_btn = self.driver.find_element(By.XPATH, "//button[contains(@title, 'Cancel')]")
                                self.driver.execute_script("arguments[0].click();", cancel_btn)
                                time.sleep(1)
                            except: pass
                    else:
                        self.update_status(f"Scheme '{target_scheme}' is already added. Skipping.")
            else:
                self.update_status("Scheme addition skipped by user. Proceeding directly to MTOC...")
        except Exception as e:
            self.update_status(f"Warning: Error processing Scheme: {e}")
        # --- NEW SCHEME LOGIC END ---

        # --- NEW MTOC VERIFICATION START (FOR NEW ENQUIRY) ---
        if target_mtoc:
            self.update_status(f"Verifying MTOC for Frame: {frame_no}...")
            try:
                # Verify MTOC column header
                self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_2_l_Product' and contains(., 'MTOC')]")))

                # Activate MTOC cell
                self.update_status("Activating MTOC cell...")
                mtoc_td = self.wait.until(EC.presence_of_element_located((By.XPATH, "//td[contains(@id, '_s_2_l_Product') and @aria-roledescription='MTOC']")))
                self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", mtoc_td)
                time.sleep(0.5)

                actions = ActionChains(self.driver)
                x_offset = (mtoc_td.size['width'] / 2) - 15
                actions.move_to_element_with_offset(mtoc_td, x_offset, 0).click().perform()
                time.sleep(1)

                mtoc_input = self.wait.until(EC.presence_of_element_located((By.XPATH, "//input[@name='Product' and contains(@class, 's_2_2_32_0')]")))
                current_mtoc = mtoc_input.get_attribute("value")
                if not current_mtoc: current_mtoc = mtoc_input.get_attribute("title")
                if not current_mtoc: current_mtoc = self.driver.execute_script("return arguments[0].value;", mtoc_input)
                current_mtoc = str(current_mtoc).strip().upper() if current_mtoc else ""
                target_mtoc_upper = str(target_mtoc).strip().upper()

                if current_mtoc == target_mtoc_upper:
                    self.update_status(f"Successfully verified MTOC: {target_mtoc_upper}")
                else:
                    self.update_status(f"MTOC mismatch. Changing from '{current_mtoc}' to '{target_mtoc_upper}'...")

                    mtoc_icon = self.wait.until(EC.element_to_be_clickable((By.ID, "s_2_2_32_0_icon")))
                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", mtoc_icon)
                    time.sleep(0.5)
                    self.driver.execute_script("arguments[0].click();", mtoc_icon)
                    time.sleep(2)

                    # Verify Pick Applet Header
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[contains(@id, 'jqgh_s_') and contains(@id, '_l_Name') and contains(., 'MTOC')]")))
                    time.sleep(1)

                    mtoc_found = False
                    for _ in range(15):
                        try:
                            mtoc_cell = self.driver.find_element(By.XPATH, f"//td[@title='{target_mtoc_upper}' and @aria-roledescription='MTOC']")
                            self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", mtoc_cell)
                            time.sleep(0.2)
                            self.driver.execute_script("arguments[0].click();", mtoc_cell)
                            time.sleep(0.5)
                            mtoc_found = True
                            break
                        except:
                            try:
                                next_btn = self.driver.find_element(By.XPATH, "//span[contains(@class, 'ui-icon-seek-next')]")
                                if "ui-state-disabled" in next_btn.get_attribute("class"): break
                                self.driver.execute_script("arguments[0].click();", next_btn)
                                time.sleep(1)
                            except: break

                    if mtoc_found:
                        try:
                            ok_btn = self.driver.find_element(By.XPATH, "//button[@name='s_3_1_45_0' or @title='Pick Product List:OK']")
                            self.driver.execute_script("arguments[0].click();", ok_btn)
                        except:
                            ok_btn = self.driver.find_element(By.XPATH, "//button[contains(@title, 'OK')]")
                            self.driver.execute_script("arguments[0].click();", ok_btn)
                        time.sleep(2)

                        mtoc_input = self.wait.until(EC.presence_of_element_located((By.XPATH, "//input[@name='Product' and contains(@class, 's_2_2_32_0')]")))
                        check_mtoc = mtoc_input.get_attribute("value")
                        if not check_mtoc: check_mtoc = mtoc_input.get_attribute("title")
                        if not check_mtoc: check_mtoc = self.driver.execute_script("return arguments[0].value;", mtoc_input)
                        check_mtoc = str(check_mtoc).strip().upper() if check_mtoc else ""

                        if check_mtoc == target_mtoc_upper:
                            self.update_status(f"Successfully verified MTOC: {target_mtoc_upper}")
                            mtoc_input.send_keys(Keys.CONTROL, 's')
                            time.sleep(1)
                        else:
                            self.update_status(f"Warning: Failed to verify MTOC after update. Found: '{check_mtoc}'")
                    else:
                        self.update_status(f"Warning: MTOC '{target_mtoc_upper}' not found in the list.")
                        try:
                            cancel_btn = self.driver.find_element(By.XPATH, "//button[contains(@title, 'Cancel')]")
                            self.driver.execute_script("arguments[0].click();", cancel_btn)
                            time.sleep(1)
                        except: pass
            except Exception as e:
                self.update_status(f"Warning: MTOC Verification Error: {e}")
        # --- NEW MTOC VERIFICATION END ---

        # --- NEW MODEL VARIANT VERIFICATION START ---
        if target_variant:
            self.update_status(f"Verifying Model Variant for Frame: {frame_no}...")
            try:
                self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_2_l_Product_Line' and contains(., 'Model Variant')]")))
                variant_td = self.wait.until(EC.presence_of_element_located((By.XPATH, "//td[contains(@id, '_s_2_l_Product_Line') and @aria-roledescription='Model Variant']")))
                self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", variant_td)

                target_var_upper = str(target_variant).strip().upper()
                current_var = ""

                for _ in range(8):
                    current_var = variant_td.get_attribute("title")
                    if not current_var: current_var = variant_td.text
                    if not current_var:
                        try:
                            var_input = self.driver.find_element(By.XPATH, "//input[@name='Product_Line']")
                            current_var = var_input.get_attribute("value") or self.driver.execute_script("return arguments[0].value;", var_input)
                        except: pass
                    current_var = str(current_var).strip().upper()

                    if current_var == target_var_upper or target_var_upper in current_var:
                        break
                    time.sleep(0.5)

                if target_var_upper in current_var or current_var == target_var_upper:
                    self.update_status("Model Verification OK.")
                else:
                    self.update_status(f"Warning: Model Variant mismatch. Expected: '{target_var_upper}', Found: '{current_var}'")
            except Exception as e:
                self.update_status(f"Warning: Model Variant Verification Error: {e}")
        # --- NEW MODEL VARIANT VERIFICATION END ---

        # --- NEW MTOC DESCRIPTION VERIFICATION START ---
        if target_desc:
            self.update_status(f"Verifying MTOC Description for Frame: {frame_no}...")
            try:
                self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_2_l_TMI_Product_Description' and contains(., 'MTOC Description')]")))
                desc_td = self.wait.until(EC.presence_of_element_located((By.XPATH, "//td[contains(@id, '_s_2_l_TMI_Product_Description') and @aria-roledescription='MTOC Description']")))
                self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", desc_td)

                target_desc_upper = str(target_desc).strip().upper()
                current_desc = ""

                for _ in range(8):
                    current_desc = desc_td.get_attribute("title")
                    if not current_desc: current_desc = desc_td.text
                    if not current_desc:
                        try:
                            desc_input = self.driver.find_element(By.XPATH, "//input[@name='TMI_Product_Description']")
                            current_desc = desc_input.get_attribute("value") or self.driver.execute_script("return arguments[0].value;", desc_input)
                        except: pass
                    current_desc = str(current_desc).strip().upper()

                    if current_desc == target_desc_upper:
                        break
                    time.sleep(0.5)

                if current_desc == target_desc_upper:
                    self.update_status("MTOC Description successfully verified.")
                else:
                    self.update_status(f"Warning: MTOC Description mismatch. Expected: '{target_desc_upper}', Found: '{current_desc}'")
            except Exception as e:
                self.update_status(f"Warning: MTOC Description Verification Error: {e}")
        # --- NEW MTOC DESCRIPTION VERIFICATION END ---

        # --- NAVIGATE TO QUOTES TAB START ---
        self.update_status("Verifying Enquiries Tabs before navigating to Quotes...")
        try:
            # Verify First Level View Bar Enquiries Tab (Without Clicking)
            self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(@href, 'sctrl') and contains(., 'Enquiries') and .//img[contains(@src, 'opportunities_icon')]]")))
            # Verify Second Level View Bar Enquiries List Tab (Without Clicking)
            self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(@href, 'sctrl') and contains(., 'Enquiries List')]")))
            self.update_status("Verified First and Second Level Enquiries Tabs. Clicking 'Quotes' tab...")

            # Click Third Level View Bar Quotes Tab
            quotes_tab = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='Quotes' and contains(@href, 'vctrl')]")))
            self.driver.execute_script("arguments[0].click();", quotes_tab)
            time.sleep(3)
            self.update_status("Successfully navigated to Quotes tab.")

            self.update_status("Clicking 'Automatic Quote' button...")
            auto_quote_btn = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//button[@title='Quotes List:Automatic Quote' or @name='s_1_1_27_0']")))
            self.driver.execute_script("arguments[0].click();", auto_quote_btn)
            self.wait_for_portal_load()
            time.sleep(3)
            self.update_status("Successfully clicked 'Automatic Quote' button.")

            # --- VERIFY AND CLICK QUOTE NUMBER START ---
            self.update_status("Verifying Quote Number generation...")

            # Verify Quote # Header
            self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_1_l_Quote_Number' and contains(., 'Quote #')]")))

            # Fetch Quote Number from grid cell hyperlink
            quote_link_element = self.wait.until(EC.presence_of_element_located((By.XPATH, "//td[contains(@id, '_l_Quote_Number') and @aria-roledescription='Quote #']//a[@name='Quote Number' or contains(@class, 'drilldown')]")))
            quote_no = quote_link_element.text
            if not quote_no: quote_no = quote_link_element.get_attribute("textContent")
            if not quote_no:
                try:
                    parent_td = self.driver.find_element(By.XPATH, "//td[contains(@id, '_l_Quote_Number') and @aria-roledescription='Quote #']")
                    quote_no = parent_td.get_attribute("title")
                except: pass
            quote_no = str(quote_no).strip() if quote_no else ""

            if quote_no:
                self.update_status(f"Generated Quote Number: {quote_no}. Verifying and saving...")

                # --- SAVE QUOTE NO TO EXCEL ---
                df.at[index, "Quote No"] = quote_no
                current_time_str = datetime.now().strftime("%d/%m/%Y %I:%M:%S %p")
                df.at[index, "Stage 2 (Quotation)"] = current_time_str
                if file_path:
                    try:
                        import openpyxl
                        wb = openpyxl.load_workbook(file_path)
                        ws = wb.active
                        c_qno = df.columns.get_loc("Quote No") + 1
                        c_stg2 = df.columns.get_loc("Stage 2 (Quotation)") + 1
                        r_idx = index + 2
                        ws.cell(row=r_idx, column=c_qno, value=quote_no)
                        ws.cell(row=r_idx, column=c_stg2, value=current_time_str)
                        wb.save(file_path)
                        self.update_status("Quote No & Stage 2 (Quotation) Date/Time saved to Excel.")
                    except Exception as ex:
                        try: df.to_excel(file_path, index=False)
                        except: pass
                        self.update_status(f"Warning: Could not save Quote No & Date to Excel: {ex}")

                self.update_status(f"Clicking on Quote Number hyperlink: {quote_no}...")
                # Attempt to click the hyperlink
                try:
                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", quote_link_element)
                    time.sleep(0.5)
                    self.driver.execute_script("arguments[0].click();", quote_link_element)
                except:
                    try:
                        # Alternative link xpath using the exact generated Quote Number text
                        quote_link = self.driver.find_element(By.XPATH, f"//td[contains(@id, '_l_Quote_Number')]//a[contains(text(), '{quote_no}') or contains(@class, 'drilldown')]")
                        self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", quote_link)
                        time.sleep(0.5)
                        self.driver.execute_script("arguments[0].click();", quote_link)
                    except Exception as click_err:
                        self.update_status(f"Warning: Could not click hyperlink: {click_err}")

                self.wait_for_portal_load()
                time.sleep(3)
                self.update_status(f"Successfully opened Quote: {quote_no}")

                # --- VERIFY QUOTE DETAILS TABS START ---
                self.update_status("Verifying navigation to Quote details tabs...")
                try:
                    # Verify First Level: Quotes (with icon)
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(., 'Quotes') and .//img[contains(@src, 'quotes_icon')]]")))
                    # Verify Second Level: List
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='List']")))
                    # Verify Third Level: Line Items
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='Line Items']")))
                    # Verify Fourth Level: Totals
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='Totals']")))

                    self.update_status("Verification Successful: Correctly navigated to Quotes -> List -> Line Items -> Totals.")
                except Exception as e:
                    self.update_status(f"Warning: Could not verify Quote details tabs: {e}")
                # --- VERIFY QUOTE DETAILS TABS END ---

                # --- VERIFY MTOC IN LINE ITEMS START ---
                if target_mtoc:
                    self.update_status(f"Verifying MTOC in Line Items for Frame: {frame_no}...")
                    try:
                        # Verify MTOC column header
                        self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_1_l_Product' and contains(., 'MTOC')]")))

                        # Locate and read the MTOC cell input
                        quote_mtoc_input = self.wait.until(EC.presence_of_element_located((By.XPATH, "//input[@name='Product' and (@id='1_Product' or contains(@aria-labelledby, 's_1_l_Product'))]")))
                        self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", quote_mtoc_input)
                        time.sleep(0.5)

                        current_quote_mtoc = quote_mtoc_input.get_attribute("value")
                        if not current_quote_mtoc: current_quote_mtoc = quote_mtoc_input.get_attribute("title")
                        if not current_quote_mtoc: current_quote_mtoc = self.driver.execute_script("return arguments[0].value;", quote_mtoc_input)

                        current_quote_mtoc = str(current_quote_mtoc).strip().upper() if current_quote_mtoc else ""
                        target_mtoc_upper = str(target_mtoc).strip().upper()

                        if current_quote_mtoc == target_mtoc_upper:
                            self.update_status(f"Successfully verified MTOC: {target_mtoc_upper}")
                        else:
                            self.update_status(f"MTOC mismatch. Changing from '{current_quote_mtoc}' to '{target_mtoc_upper}'...")

                            try:
                                # Click Pick Icon
                                try:
                                    quote_mtoc_icon = self.driver.find_element(By.XPATH, "//span[@id='s_1_2_203_0_icon'] | //span[contains(@class, 'siebui-icon-pick') and ancestor::td[contains(@aria-labelledby, 's_1_l_Product')]]")
                                except:
                                    quote_mtoc_icon = quote_mtoc_input.find_element(By.XPATH, "./following-sibling::span[contains(@class, 'siebui-icon-pick')] | ./parent::*/span[contains(@class, 'siebui-icon-pick')]")

                                self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", quote_mtoc_icon)
                                time.sleep(0.5)
                                self.driver.execute_script("arguments[0].click();", quote_mtoc_icon)
                                time.sleep(2) # Wait for Pick Product popup

                                # Verify Popup MTOC Title
                                self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[contains(@id, 'jqgh_s_') and contains(@id, '_l_Name') and contains(., 'MTOC')]")))
                                time.sleep(1) # Wait for grid data to load

                                # Search and select MTOC in popup
                                mtoc_cell_xpath = f"//td[@title='{target_mtoc_upper}' and contains(@aria-labelledby, '_l_Name')]"
                                mtoc_found = False

                                try:
                                    mtoc_cell = self.driver.find_element(By.XPATH, mtoc_cell_xpath)
                                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", mtoc_cell)
                                    time.sleep(0.2)
                                    self.driver.execute_script("arguments[0].click();", mtoc_cell)
                                    time.sleep(0.5)
                                    mtoc_found = True
                                except:
                                    # Fallback pagination loop
                                    for _ in range(15):
                                        try:
                                            next_btn = self.driver.find_element(By.XPATH, "//span[contains(@class, 'ui-icon-seek-next')]")
                                            if "ui-state-disabled" in next_btn.get_attribute("class"): break
                                            self.driver.execute_script("arguments[0].click();", next_btn)
                                            time.sleep(1)
                                            mtoc_cell = self.driver.find_element(By.XPATH, mtoc_cell_xpath)
                                            self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", mtoc_cell)
                                            time.sleep(0.2)
                                            self.driver.execute_script("arguments[0].click();", mtoc_cell)
                                            time.sleep(0.5)
                                            mtoc_found = True
                                            break
                                        except: pass

                                if mtoc_found:
                                    # Click OK
                                    ok_btn = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//button[@title='Pick Product List:OK' or contains(text(), 'OK')]")))
                                    self.driver.execute_script("arguments[0].click();", ok_btn)
                                    time.sleep(2) # Wait for popup to close

                                    # Verify Again
                                    quote_mtoc_input = self.wait.until(EC.presence_of_element_located((By.XPATH, "//input[@name='Product' and (@id='1_Product' or contains(@aria-labelledby, 's_1_l_Product'))]")))
                                    check_mtoc = quote_mtoc_input.get_attribute("value")
                                    if not check_mtoc: check_mtoc = quote_mtoc_input.get_attribute("title")
                                    if not check_mtoc: check_mtoc = self.driver.execute_script("return arguments[0].value;", quote_mtoc_input)
                                    check_mtoc = str(check_mtoc).strip().upper() if check_mtoc else ""

                                    if check_mtoc == target_mtoc_upper:
                                        self.update_status(f"Successfully updated and verified MTOC: {target_mtoc_upper}")
                                        try:
                                            quote_mtoc_input.send_keys(Keys.CONTROL, 's')
                                        except: pass
                                        time.sleep(1)
                                    else:
                                        raise Exception(f"Failed to verify MTOC after update. Found: '{check_mtoc}'")
                                else:
                                    raise Exception(f"MTOC '{target_mtoc_upper}' not found in the pick list.")

                            except Exception as e:
                                self.update_status(f"Warning: Failed to auto-correct MTOC: {e}")
                                try:
                                    cancel_btn = self.driver.find_element(By.XPATH, "//button[contains(@title, 'Cancel')]")
                                    self.driver.execute_script("arguments[0].click();", cancel_btn)
                                    time.sleep(1)
                                except: pass

                                self.pause_automation()
                                while getattr(self, 'is_paused', False):
                                    self.sync_browser_controls("⏸️ Fix MTOC manually & click Play ▶️")
                                    time.sleep(1)
                                    # --- FIX: Browser Play button se resume karo ---
                                    try:
                                        browser_state = self.driver.execute_script("return window.hiRiseAutomationState ? window.hiRiseAutomationState.action : sessionStorage.getItem('hiRiseState');")
                                        if browser_state == 'running':
                                            self.is_paused = False
                                    except:
                                        pass
                                    if getattr(self, 'cancel_requested', False):
                                        break
                    except Exception as e:
                        self.update_status(f"Warning: MTOC Verification Error: {e}")
                # --- VERIFY MTOC IN LINE ITEMS END ---

                # --- VERIFY MODEL VARIANT IN LINE ITEMS START ---
                if target_variant:
                    self.update_status(f"Verifying Model Variant in Line Items for Frame: {frame_no}...")
                    try:
                        self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_1_l_TMI_Product_Line' and contains(., 'Model Variant')]")))

                        variant_input = self.wait.until(EC.presence_of_element_located((By.XPATH, "//input[@name='TMI_Product_Line' and (@id='1_TMI_Product_Line' or contains(@aria-labelledby, 's_1_l_TMI_Product_Line'))]")))
                        self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", variant_input)
                        time.sleep(0.5)

                        current_var = variant_input.get_attribute("value")
                        if not current_var: current_var = variant_input.get_attribute("title")
                        if not current_var: current_var = self.driver.execute_script("return arguments[0].value;", variant_input)

                        current_var = str(current_var).strip().upper() if current_var else ""
                        target_var_upper = str(target_variant).strip().upper()

                        if current_var == target_var_upper or target_var_upper in current_var:
                            self.update_status(f"Successfully verified Model Variant: {target_var_upper}")
                        else:
                            self.update_status(f"Warning: Model Variant mismatch. Expected: '{target_var_upper}', Found: '{current_var}'")
                            self.pause_automation()
                            while getattr(self, 'is_paused', False):
                                self.sync_browser_controls("⏸️ Fix Model Variant manually & click Play ▶️")
                                time.sleep(1)
                                # --- FIX: Browser Play button se resume karo ---
                                try:
                                    browser_state = self.driver.execute_script("return window.hiRiseAutomationState ? window.hiRiseAutomationState.action : sessionStorage.getItem('hiRiseState');")
                                    if browser_state == 'running':
                                        self.is_paused = False
                                except:
                                    pass
                                if getattr(self, 'cancel_requested', False):
                                    break
                    except Exception as e:
                        self.update_status(f"Warning: Model Variant Verification Error: {e}")
                # --- VERIFY MODEL VARIANT IN LINE ITEMS END ---

                # --- VERIFY MTOC DESCRIPTION IN LINE ITEMS START ---
                if target_desc:
                    self.update_status(f"Verifying MTOC Description in Line Items for Frame: {frame_no}...")
                    try:
                        self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_1_l_TMI_Product_Description' and contains(., 'MTOC Description')]")))

                        desc_input = self.wait.until(EC.presence_of_element_located((By.XPATH, "//input[@name='TMI_Product_Description' and (@id='1_TMI_Product_Description' or contains(@aria-labelledby, 's_1_l_TMI_Product_Description'))]")))
                        self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", desc_input)
                        time.sleep(0.5)

                        current_desc = desc_input.get_attribute("value")
                        if not current_desc: current_desc = desc_input.get_attribute("title")
                        if not current_desc: current_desc = self.driver.execute_script("return arguments[0].value;", desc_input)

                        current_desc = str(current_desc).strip().upper() if current_desc else ""
                        target_desc_upper = str(target_desc).strip().upper()

                        if current_desc == target_desc_upper:
                            self.update_status(f"Successfully verified MTOC Description: {target_desc_upper}")
                        else:
                            self.update_status(f"Warning: MTOC Description mismatch. Expected: '{target_desc_upper}', Found: '{current_desc}'")
                            self.pause_automation()
                            while getattr(self, 'is_paused', False):
                                self.sync_browser_controls("⏸️ Fix MTOC Description manually & click Play ▶️")
                                time.sleep(1)
                                # --- FIX: Browser Play button se resume karo ---
                                try:
                                    browser_state = self.driver.execute_script("return window.hiRiseAutomationState ? window.hiRiseAutomationState.action : sessionStorage.getItem('hiRiseState');")
                                    if browser_state == 'running':
                                        self.is_paused = False
                                except:
                                    pass
                                if getattr(self, 'cancel_requested', False):
                                    break
                    except Exception as e:
                        self.update_status(f"Warning: MTOC Description Verification Error: {e}")
                # --- VERIFY MTOC DESCRIPTION IN LINE ITEMS END ---

                # --- READ AND SAVE DISCOUNT START ---
                self.update_status(f"Reading Discount in Line Items for Frame: {frame_no}...")
                try:
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_1_l_JLR_Discount' and contains(., 'Discount')]")))

                    discount_cell = self.wait.until(EC.presence_of_element_located((By.XPATH, "//td[contains(@id, '_s_1_l_JLR_Discount') and @aria-roledescription='Discount']")))
                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", discount_cell)
                    time.sleep(0.5)

                    discount_val = discount_cell.get_attribute("title")
                    if not discount_val: discount_val = discount_cell.text
                    if not discount_val:
                        try:
                            discount_input = self.driver.find_element(By.XPATH, "//input[@name='JLR_Discount']")
                            discount_val = discount_input.get_attribute("value") or self.driver.execute_script("return arguments[0].value;", discount_input)
                        except: pass

                    discount_val = str(discount_val).strip() if discount_val else "0"
                    if not discount_val: discount_val = "0"

                    self.update_status(f"Discount read from portal: {discount_val}")

                    # Save to Excel
                    df.at[index, "Discount"] = discount_val
                    if file_path:
                        try:
                            import openpyxl
                            wb = openpyxl.load_workbook(file_path)
                            ws = wb.active
                            c_disc = df.columns.get_loc("Discount") + 1
                            r_idx = index + 2
                            ws.cell(row=r_idx, column=c_disc, value=discount_val)
                            wb.save(file_path)
                            self.update_status(f"Discount '{discount_val}' saved to Excel successfully.")
                        except Exception as ex:
                            try: df.to_excel(file_path, index=False)
                            except: pass
                            self.update_status(f"Warning: Could not save Discount to Excel: {ex}")
                except Exception as e:
                    self.update_status(f"Warning: Discount Read/Save Error: {e}")
                # --- READ AND SAVE DISCOUNT END ---

                # --- READ AND SAVE SCHEME DISCOUNT AMOUNT START ---
                self.update_status(f"Reading Scheme Discount Amount in Line Items for Frame: {frame_no}...")
                try:
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_1_l_TMI_Scheme_Discount_Amount' and contains(., 'Scheme Discount Amount')]")))

                    sch_disc_cell = self.wait.until(EC.presence_of_element_located((By.XPATH, "//td[contains(@id, '_s_1_l_TMI_Scheme_Discount_Amount') and @aria-roledescription='Scheme Discount Amount']")))
                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", sch_disc_cell)
                    time.sleep(0.5)

                    sch_disc_val = sch_disc_cell.get_attribute("title")
                    if not sch_disc_val: sch_disc_val = sch_disc_cell.text
                    if not sch_disc_val:
                        try:
                            sch_disc_input = self.driver.find_element(By.XPATH, "//input[@name='TMI_Scheme_Discount_Amount']")
                            sch_disc_val = sch_disc_input.get_attribute("value") or self.driver.execute_script("return arguments[0].value;", sch_disc_input)
                        except: pass

                    sch_disc_val = str(sch_disc_val).strip() if sch_disc_val else "0"
                    if not sch_disc_val: sch_disc_val = "0"

                    self.update_status(f"Scheme Discount Amount read from portal: {sch_disc_val}")

                    # Save to Excel
                    df.at[index, "Scheme Discount Amount"] = sch_disc_val
                    if file_path:
                        try:
                            import openpyxl
                            wb = openpyxl.load_workbook(file_path)
                            ws = wb.active
                            c_sch_disc = df.columns.get_loc("Scheme Discount Amount") + 1
                            r_idx = index + 2
                            ws.cell(row=r_idx, column=c_sch_disc, value=sch_disc_val)
                            wb.save(file_path)
                            self.update_status(f"Scheme Discount '{sch_disc_val}' saved to Excel successfully.")
                        except Exception as ex:
                            try: df.to_excel(file_path, index=False)
                            except: pass
                            self.update_status(f"Warning: Could not save Scheme Discount Amount to Excel: {ex}")
                except Exception as e:
                    self.update_status(f"Warning: Scheme Discount Amount Read/Save Error: {e}")
                # --- READ AND SAVE SCHEME DISCOUNT AMOUNT END ---

                # --- READ AND SAVE INSTITUTIONAL DISCOUNT START ---
                self.update_status(f"Reading Institutional Discount in Line Items for Frame: {frame_no}...")
                try:
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_1_l_TMI_Institutional_Discount' and contains(., 'Institutional Discount')]")))

                    inst_disc_cell = self.wait.until(EC.presence_of_element_located((By.XPATH, "//td[contains(@id, '_s_1_l_TMI_Institutional_Discount') and @aria-roledescription='Institutional Discount']")))
                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", inst_disc_cell)
                    time.sleep(0.5)

                    inst_disc_val = inst_disc_cell.get_attribute("title")
                    if not inst_disc_val: inst_disc_val = inst_disc_cell.text
                    if not inst_disc_val:
                        try:
                            inst_disc_input = self.driver.find_element(By.XPATH, "//input[@name='TMI_Institutional_Discount']")
                            inst_disc_val = inst_disc_input.get_attribute("value") or self.driver.execute_script("return arguments[0].value;", inst_disc_input)
                        except: pass

                    inst_disc_val = str(inst_disc_val).strip() if inst_disc_val else "0"
                    if not inst_disc_val: inst_disc_val = "0"

                    self.update_status(f"Institutional Discount read from portal: {inst_disc_val}")

                    # Save to Excel
                    df.at[index, "Institutional Discount"] = inst_disc_val
                    if file_path:
                        try:
                            import openpyxl
                            wb = openpyxl.load_workbook(file_path)
                            ws = wb.active
                            c_inst_disc = df.columns.get_loc("Institutional Discount") + 1
                            r_idx = index + 2
                            ws.cell(row=r_idx, column=c_inst_disc, value=inst_disc_val)
                            wb.save(file_path)
                            self.update_status(f"Institutional Discount '{inst_disc_val}' saved to Excel successfully.")
                        except Exception as ex:
                            try: df.to_excel(file_path, index=False)
                            except: pass
                            self.update_status(f"Warning: Could not save Institutional Discount to Excel: {ex}")
                except Exception as e:
                    self.update_status(f"Warning: Institutional Discount Read/Save Error: {e}")
                # --- READ AND SAVE INSTITUTIONAL DISCOUNT END ---

                # --- READ AND SAVE DISCOUNT TO CSD ON TRADE START ---
                self.update_status(f"Reading Discount to CSD on Trade in Line Items for Frame: {frame_no}...")
                try:
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_1_l_Discount_to_CSD_on_Trade' and contains(., 'Discount to CSD on Trade')]")))

                    csd_disc_cell = self.wait.until(EC.presence_of_element_located((By.XPATH, "//td[contains(@id, '_s_1_l_Discount_to_CSD_on_Trade') and @aria-roledescription='Discount to CSD on Trade']")))
                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", csd_disc_cell)
                    time.sleep(0.5)

                    csd_disc_val = csd_disc_cell.get_attribute("title")
                    if not csd_disc_val: csd_disc_val = csd_disc_cell.text
                    if not csd_disc_val:
                        try:
                            csd_disc_input = self.driver.find_element(By.XPATH, "//input[@name='Discount_to_CSD_on_Trade']")
                            csd_disc_val = csd_disc_input.get_attribute("value") or self.driver.execute_script("return arguments[0].value;", csd_disc_input)
                        except: pass

                    csd_disc_val = str(csd_disc_val).strip() if csd_disc_val else "0"
                    if not csd_disc_val: csd_disc_val = "0"

                    self.update_status(f"Discount to CSD on Trade read from portal: {csd_disc_val}")

                    # Save to Excel
                    df.at[index, "Discount to CSD on Trade"] = csd_disc_val
                    if file_path:
                        try:
                            import openpyxl
                            wb = openpyxl.load_workbook(file_path)
                            ws = wb.active
                            c_csd_disc = df.columns.get_loc("Discount to CSD on Trade") + 1
                            r_idx = index + 2
                            ws.cell(row=r_idx, column=c_csd_disc, value=csd_disc_val)
                            wb.save(file_path)
                            self.update_status(f"Discount to CSD on Trade '{csd_disc_val}' saved to Excel successfully.")
                        except Exception as ex:
                            try: df.to_excel(file_path, index=False)
                            except: pass
                            self.update_status(f"Warning: Could not save Discount to CSD on Trade to Excel: {ex}")
                except Exception as e:
                    self.update_status(f"Warning: Discount to CSD on Trade Read/Save Error: {e}")
                # --- READ AND SAVE DISCOUNT TO CSD ON TRADE END ---

                # --- READ AND SAVE KPKB DISCOUNT START ---
                self.update_status(f"Reading KPKB Discount in Line Items for Frame: {frame_no}...")
                try:
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_1_l_TMI_CPC_Discount' and contains(., 'KPKB Discount')]")))

                    kpkb_disc_cell = self.wait.until(EC.presence_of_element_located((By.XPATH, "//td[contains(@id, '_s_1_l_TMI_CPC_Discount') and @aria-roledescription='KPKB Discount']")))
                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", kpkb_disc_cell)
                    time.sleep(0.5)

                    kpkb_disc_val = kpkb_disc_cell.get_attribute("title")
                    if not kpkb_disc_val: kpkb_disc_val = kpkb_disc_cell.text
                    if not kpkb_disc_val:
                        try:
                            kpkb_disc_input = self.driver.find_element(By.XPATH, "//input[@name='TMI_CPC_Discount']")
                            kpkb_disc_val = kpkb_disc_input.get_attribute("value") or self.driver.execute_script("return arguments[0].value;", kpkb_disc_input)
                        except: pass

                    kpkb_disc_val = str(kpkb_disc_val).strip() if kpkb_disc_val else "0"
                    if not kpkb_disc_val: kpkb_disc_val = "0"

                    self.update_status(f"KPKB Discount read from portal: {kpkb_disc_val}")

                    # Save to Excel
                    df.at[index, "KPKB Discount"] = kpkb_disc_val
                    if file_path:
                        try:
                            import openpyxl
                            wb = openpyxl.load_workbook(file_path)
                            ws = wb.active
                            c_kpkb_disc = df.columns.get_loc("KPKB Discount") + 1
                            r_idx = index + 2
                            ws.cell(row=r_idx, column=c_kpkb_disc, value=kpkb_disc_val)
                            wb.save(file_path)
                            self.update_status(f"KPKB Discount '{kpkb_disc_val}' saved to Excel successfully.")
                        except Exception as ex:
                            try: df.to_excel(file_path, index=False)
                            except: pass
                            self.update_status(f"Warning: Could not save KPKB Discount to Excel: {ex}")
                except Exception as e:
                    self.update_status(f"Warning: KPKB Discount Read/Save Error: {e}")
                # --- READ AND SAVE KPKB DISCOUNT END ---

                # --- VERIFY QUOTE DETAILS TABS AGAIN START ---
                self.update_status("Verifying Quote details tabs again before reading final amount...")
                try:
                    # Verify First Level: Quotes (with icon)
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(., 'Quotes') and .//img[contains(@src, 'quotes_icon')]]")))
                    # Verify Second Level: List
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='List']")))
                    # Verify Third Level: Line Items
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='Line Items']")))
                    # Verify Fourth Level: Totals
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='Totals']")))

                    self.update_status("Verification Successful: Still on Quotes -> List -> Line Items -> Totals.")
                except Exception as e:
                    self.update_status(f"Warning: Could not verify Quote details tabs again: {e}")
                # --- VERIFY QUOTE DETAILS TABS AGAIN END ---

                # --- NAVIGATE TO BOOKING TAB START ---
                try:
                    self.update_status("Verifying tabs before navigating to Booking: First Level (Quotes), Second Level (List), Third Level (Booking)...")
                    # Verify First Level: Quotes (with icon)
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(., 'Quotes') and .//img[contains(@src, 'quotes_icon')]]")))
                    # Verify Second Level: List
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='List']")))
                    # Verify Third Level: Booking (Find and Ensure Clickable)
                    booking_tab = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='Booking' and contains(@href, 'vctrl')]")))

                    self.update_status("Verification Successful. Clicking Booking tab...")
                    self.driver.execute_script("arguments[0].click();", booking_tab)
                    time.sleep(3)
                    self.update_status("Successfully navigated to Booking tab.")
                except Exception as e:
                    self.update_status(f"Warning: Could not navigate or verify Booking tab: {e}")
                # --- NAVIGATE TO BOOKING TAB END ---

                # --- CREATE BOOKING START ---
                self.update_status("Clicking 'Create Booking' button...")
                try:
                    self.click_siebel_button("Orders List:Create Booking")
                    self.wait_for_portal_load()
                    time.sleep(3)
                    self.update_status("Successfully clicked 'Create Booking' button.")
                except Exception as e:
                    self.update_status(f"Warning: Could not click 'Create Booking' button: {e}")
                    self.pause_automation()
                    while getattr(self, 'is_paused', False):
                        self.sync_browser_controls("⏸️ Click 'Create Booking' manually & click Play ▶️")
                        time.sleep(1)
                        # --- FIX: Browser Play button se resume karo ---
                        try:
                            browser_state = self.driver.execute_script("return window.hiRiseAutomationState ? window.hiRiseAutomationState.action : sessionStorage.getItem('hiRiseState');")
                            if browser_state == 'running':
                                self.is_paused = False
                        except:
                            pass
                        if getattr(self, 'cancel_requested', False):
                            break
                # --- CREATE BOOKING END ---

                # --- READ AND SAVE BOOKING REFERENCE NUMBER START ---
                self.update_status("Verifying 'Booking Reference Number' title...")
                try:
                    # Title header ko verify karna
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_2_l_Order_Number' and contains(., 'Booking Reference Number')]")))

                    self.update_status("Extracting Booking Reference Number...")
                    booking_ref_input = self.wait.until(EC.presence_of_element_located((By.NAME, "Order_Number")))
                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", booking_ref_input)
                    time.sleep(0.5)

                    booking_ref_val = booking_ref_input.get_attribute("value")
                    if not booking_ref_val: booking_ref_val = booking_ref_input.get_attribute("title")
                    if not booking_ref_val: booking_ref_val = self.driver.execute_script("return arguments[0].value;", booking_ref_input)

                    booking_ref_val = str(booking_ref_val).strip() if booking_ref_val else ""

                    if booking_ref_val:
                        self.update_status(f"Successfully read Booking Reference Number: {booking_ref_val}")

                        # Save to Excel
                        df.at[index, "Booking Reference Number"] = booking_ref_val
                        if file_path:
                            try:
                                import openpyxl
                                wb = openpyxl.load_workbook(file_path)
                                ws = wb.active
                                c_bref = df.columns.get_loc("Booking Reference Number") + 1
                                r_idx = index + 2
                                ws.cell(row=r_idx, column=c_bref, value=booking_ref_val)
                                wb.save(file_path)
                                self.update_status(f"Booking Reference '{booking_ref_val}' saved to Excel successfully.")
                            except Exception as ex:
                                try: df.to_excel(file_path, index=False)
                                except: pass
                                self.update_status(f"Warning: Could not save Booking Reference Number to Excel: {ex}")
                    else:
                        self.update_status("Warning: Booking Reference Number is blank.")
                except Exception as e:
                    self.update_status(f"Warning: Failed to read Booking Reference Number: {e}")
                # --- READ AND SAVE BOOKING REFERENCE NUMBER END ---

                # --- READ AND SAVE BOOKING DATE START ---
                self.update_status("Verifying 'Booking Date' title...")
                try:
                    # Title header ko verify karna
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_2_l_Order_Date' and contains(., 'Booking Date')]")))

                    self.update_status("Extracting Booking Date...")
                    b_date_cell = self.wait.until(EC.presence_of_element_located((By.XPATH, "//td[contains(@id, '_s_2_l_Order_Date') and @aria-roledescription='Booking Date']")))
                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", b_date_cell)
                    time.sleep(0.5)

                    b_date_val = b_date_cell.get_attribute("title")
                    if not b_date_val: b_date_val = b_date_cell.text

                    b_date_val = str(b_date_val).strip() if b_date_val else ""

                    if b_date_val:
                        self.update_status(f"Successfully read Booking Date: {b_date_val}")

                        # Save to Excel
                        df.at[index, "Stage 3 (Booking)"] = b_date_val
                        if file_path:
                            try:
                                import openpyxl
                                wb = openpyxl.load_workbook(file_path)
                                ws = wb.active
                                c_bdate = df.columns.get_loc("Stage 3 (Booking)") + 1
                                r_idx = index + 2
                                ws.cell(row=r_idx, column=c_bdate, value=b_date_val)
                                wb.save(file_path)
                                self.update_status(f"Booking Date '{b_date_val}' saved to Excel successfully.")
                            except Exception as ex:
                                try: df.to_excel(file_path, index=False)
                                except: pass
                                self.update_status(f"Warning: Could not save Booking Date to Excel: {ex}")
                    else:
                        self.update_status("Warning: Booking Date is blank.")
                except Exception as e:
                    self.update_status(f"Warning: Failed to read Booking Date: {e}")
                # --- READ AND SAVE BOOKING DATE END ---

                # --- CLICK BOOKING REFERENCE HYPERLINK START ---
                self.update_status("Verifying 'Booking Reference Number' title before clicking hyperlink...")
                try:
                    # Verify Title Header again
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_2_l_Order_Number' and contains(., 'Booking Reference Number')]")))

                    self.update_status("Clicking Booking Reference Number hyperlink...")
                    b_ref_link = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//td[contains(@id, '_s_2_l_Order_Number') and @aria-roledescription='Booking Reference Number']//a")))
                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", b_ref_link)
                    time.sleep(0.5)
                    self.driver.execute_script("arguments[0].click();", b_ref_link)

                    self.wait_for_portal_load()
                    time.sleep(3)
                    self.update_status("Successfully clicked Booking Reference Number hyperlink.")
                except Exception as e:
                    self.update_status(f"Warning: Failed to click Booking Reference Number hyperlink: {e}")
                # --- CLICK BOOKING REFERENCE HYPERLINK END ---

                # --- VERIFY BOOKING DETAILS TABS START ---
                self.update_status("Verifying navigation to Booking details tabs...")
                try:
                    # Verify First Level: Booking (with icon)
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(., 'Booking') and .//img[contains(@src, 'orders_icon')]]")))
                    # Verify Second Level: List
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='List']")))
                    # Verify Third Level: Line Items
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='Line Items']")))
                    # Verify Fourth Level: Line Details
                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='Line Details']")))

                    self.update_status("Verification Successful: Reached Booking -> List -> Line Items -> Line Details.")
                except Exception as e:
                    self.update_status(f"Warning: Could not verify Booking details tabs: {e}")
                    self.pause_automation()
                    while getattr(self, 'is_paused', False):
                        self.sync_browser_controls("⏸️ Fix Tab Issue manually & click Play ▶️")
                        time.sleep(1)
                        # --- FIX: Browser Play button se resume karo ---
                        try:
                            browser_state = self.driver.execute_script("return window.hiRiseAutomationState ? window.hiRiseAutomationState.action : sessionStorage.getItem('hiRiseState');")
                            if browser_state == 'running':
                                self.is_paused = False
                        except:
                            pass
                        if getattr(self, 'cancel_requested', False):
                            break
                # --- VERIFY BOOKING DETAILS TABS END ---
            else:
                self.update_status("Warning: Quote Number was not found after Automatic Quote.")
                raise Exception("Quote Number generated is blank.")
        except Exception as e:
            self.update_status(f"Error during Quote Verification: {e}")
            self.pause_automation()
            while getattr(self, 'is_paused', False):
                self.sync_browser_controls("⏸️ Fix Quote issue manually & click Play ▶️")
                time.sleep(1)
                # --- FIX: Browser Play button se resume karo ---
                try:
                    browser_state = self.driver.execute_script("return window.hiRiseAutomationState ? window.hiRiseAutomationState.action : sessionStorage.getItem('hiRiseState');")
                    if browser_state == 'running':
                        self.is_paused = False
                except:
                    pass
                if getattr(self, 'cancel_requested', False):
                    break
        # --- VERIFY AND CLICK QUOTE NUMBER END ---


    def run_single_invoice_logic(self, df, file_path=None):
        # --- Safety Check: Verify if Browser is still open ---
        if self.driver is None:
            self.error_occurred.emit("Login Required", "Login not detected. Please login first.")
            self.update_status("Task Aborted: Login required.")
            return
            
        self.reset_browser_state() # नया काम शुरू होने से पहले पुराना स्टेट हटा दें

        # 1. Identify Branch Column in Excel
        branch_col = next((col for col in df.columns if "branch" in str(col).lower()), None)
        
        # 1.5 Identify Mobile Number Column in Excel
        mobile_col = next((col for col in df.columns if "mobile" in str(col).lower()), None)
        frame_col = next((col for col in df.columns if "frame" in str(col).lower()), None)
        finance_col = next((col for col in df.columns if "finance" in str(col).lower()), None)
        engine_col = next((col for col in df.columns if "engine" in str(col).lower()), None)
        customer_col = next((col for col in df.columns if "customer" in str(col).lower() or "name" in str(col).lower()), None)
        addr1_col = next((col for col in df.columns if "address 1" in str(col).lower() or "add 1" in str(col).lower()), None)
        addr2_col = next((col for col in df.columns if "address 2" in str(col).lower() or "add 2" in str(col).lower()), None)
        loc_col = next((col for col in df.columns if "location" in str(col).lower()), None)
        pin_col = next((col for col in df.columns if "pin" in str(col).lower() or "zip" in str(col).lower()), None)
        mobile2_col = next((col for col in df.columns if "mobile" in str(col).lower() and "2" in str(col).lower()), None)
        exec_col = next((col for col in df.columns if "executive" in str(col).lower()), None)
        variant_col = next((col for col in df.columns if "variant" in str(col).lower()), None)
        
        # Prepare new columns for Enquiry No & Stage 1 Date
        if "Enquiry No" not in df.columns:
            if exec_col:
                try:
                    exec_idx = df.columns.tolist().index(exec_col)
                    df.insert(exec_idx + 1, "Enquiry No", "")
                except:
                    df["Enquiry No"] = ""
            else:
                df["Enquiry No"] = ""
                
        if "Stage 1 (Enquiry)" not in df.columns:
            try:
                enq_idx = df.columns.tolist().index("Enquiry No")
                df.insert(enq_idx + 1, "Stage 1 (Enquiry)", "")
            except:
                df["Stage 1 (Enquiry)"] = ""
                
        if "Quote No" not in df.columns:
            try:
                stg_idx = df.columns.tolist().index("Stage 1 (Enquiry)")
                df.insert(stg_idx + 1, "Quote No", "")
            except:
                df["Quote No"] = ""
                
        if "Stage 2 (Quotation)" not in df.columns:
            try:
                quote_idx = df.columns.tolist().index("Quote No")
                df.insert(quote_idx + 1, "Stage 2 (Quotation)", "")
            except:
                df["Stage 2 (Quotation)"] = ""
                
        if "Discount" not in df.columns:
            try:
                stg2_idx = df.columns.tolist().index("Stage 2 (Quotation)")
                df.insert(stg2_idx + 1, "Discount", "")
            except:
                df["Discount"] = ""
                
        if "Scheme Discount Amount" not in df.columns:
            try:
                disc_idx = df.columns.tolist().index("Discount")
                df.insert(disc_idx + 1, "Scheme Discount Amount", "")
            except:
                df["Scheme Discount Amount"] = ""
                
        if "Institutional Discount" not in df.columns:
            try:
                sch_idx = df.columns.tolist().index("Scheme Discount Amount")
                df.insert(sch_idx + 1, "Institutional Discount", "")
            except:
                df["Institutional Discount"] = ""
                
        if "Discount to CSD on Trade" not in df.columns:
            try:
                inst_idx = df.columns.tolist().index("Institutional Discount")
                df.insert(inst_idx + 1, "Discount to CSD on Trade", "")
            except:
                df["Discount to CSD on Trade"] = ""
                
        if "KPKB Discount" not in df.columns:
            try:
                csd_idx = df.columns.tolist().index("Discount to CSD on Trade")
                df.insert(csd_idx + 1, "KPKB Discount", "")
            except:
                df["KPKB Discount"] = ""
                
        if "Booking Reference Number" not in df.columns:
            try:
                kpkb_idx = df.columns.tolist().index("KPKB Discount")
                df.insert(kpkb_idx + 1, "Booking Reference Number", "")
            except:
                df["Booking Reference Number"] = ""
                
        if "Stage 3 (Booking)" not in df.columns:
            try:
                bref_idx = df.columns.tolist().index("Booking Reference Number")
                df.insert(bref_idx + 1, "Stage 3 (Booking)", "")
            except:
                df["Stage 3 (Booking)"] = ""
                
        if not mobile_col:
            self.error_occurred.emit("Column Missing", "Excel file must contain a 'Mobile Number' column.")
            self.update_status("Task Aborted: Mobile number column missing.")
            return
        
        self.update_status(f"Starting to process {len(df)} invoices in order...")
        
        last_processed_branch = None
        last_enq_type = None
        last_cust_type = None
        last_enq_source = None

        try:
            conn = self.get_db_connection()
            cursor = conn.cursor()
            
            # 2. Loop through each row in the exact sequence provided by windows.py
            for index, row in df.iterrows():
                def highlight_cell(col_name):
                    if file_path and col_name in df.columns:
                        try:
                            import openpyxl
                            from openpyxl.styles import PatternFill
                            wb = openpyxl.load_workbook(file_path)
                            ws = wb.active
                            c_idx = df.columns.get_loc(col_name) + 1
                            r_idx = index + 2
                            red_fill = PatternFill(start_color="FFFFC7CE", end_color="FFFFC7CE", fill_type="solid")
                            ws.cell(row=r_idx, column=c_idx).fill = red_fill
                            wb.save(file_path)
                            self.update_status(f"Cell '{col_name}' highlighted in Red in Excel.")
                        except Exception as ex:
                            pass
                            
                try:
                    status_msg = f"Processing Invoice {index + 1} of {len(df)}"
                    self.sync_browser_controls(status_msg)
                    
                    # --- Fetch Model Details from Database using Frame No ---
                    target_category = ""
                    target_model = ""
                    target_variant = ""
                    target_mtoc = ""
                    target_desc = ""
                    frame_no = str(row[frame_col]).strip() if frame_col else ""
                    if frame_no.endswith('.0'): frame_no = frame_no[:-2]
                    
                    engine_no = str(row[engine_col]).strip() if engine_col else ""
                    if engine_no.endswith('.0'): engine_no = engine_no[:-2]
                    
                    if frame_no:
                        cursor.execute("SELECT ModelCategory, ModelName, ModelVariant, MTOC, DescriptionName FROM VehicleStock WHERE FrameNo = %s", (frame_no,))
                        db_row = cursor.fetchone()
                        if db_row:
                            target_category = str(db_row[0]).strip() if db_row[0] else ""
                            target_model = str(db_row[1]).strip() if db_row[1] else ""
                            target_variant = str(db_row[2]).strip() if db_row[2] else ""
                            target_mtoc = str(db_row[3]).strip() if db_row[3] else ""
                            target_desc = str(db_row[4]).strip() if db_row[4] else ""
                        else:
                            self.update_status(f"Warning: Frame '{frame_no}' not found in database.")
                            if frame_col: highlight_cell(frame_col)
                            if engine_col: highlight_cell(engine_col)
                            
                    if variant_col:
                        excel_variant = str(row[variant_col]).strip()
                        if excel_variant and excel_variant.lower() not in ['nan', 'nat', 'none', 'null'] and target_variant:
                            if excel_variant.upper() != target_variant.upper():
                                self.update_status("Warning: Excel Variant does not match Database Variant. Highlighting...")
                                highlight_cell(variant_col)
    
                    # --- 1. Cancel / Stop Check ---
                    if getattr(self, 'cancel_requested', False):
                        self.update_status("Invoice process cancelled by user. 🛑")
                        self.cancel_requested = False
                        break
                        
                    # --- 2. Pause / Play Check ---
                    while getattr(self, 'is_paused', False):
                        self.sync_browser_controls(f"⏸️ Paused - {status_msg}")
                        time.sleep(1) # जब तक Pause है, लूप 1-1 सेकंड रुक कर इंतज़ार करेगा
                        # --- FIX: Browser Play button se resume karo ---
                        try:
                            browser_state = self.driver.execute_script("return window.hiRiseAutomationState ? window.hiRiseAutomationState.action : sessionStorage.getItem('hiRiseState');")
                            if browser_state == 'running':
                                self.is_paused = False
                        except:
                            pass
                        if getattr(self, 'cancel_requested', False):
                            break
                            
                    if getattr(self, 'cancel_requested', False):
                        self.update_status("Invoice process cancelled by user. 🛑")
                        self.cancel_requested = False
                        break
                        
                    branch_name = str(row[branch_col]).strip() if branch_col else "Unknown"
                    
                    # Status bar me dikhayega ki kaunse number ka invoice ban raha hai aur branch kya hai
                    self.update_status(f"Processing Invoice {index + 1}/{len(df)} (Branch: {branch_name})...")
                    
                    # 3. Position Change Logic: Agar nayi branch aayi hai ya pehla invoice hai
                    if branch_name != last_processed_branch and branch_name != "Unknown":
                        # Database se us branch ki position fetch karna
                        cursor.execute("SELECT Position FROM Branches WHERE BranchName = %s", (branch_name,))
                        pos_row = cursor.fetchone()
                        target_pos = pos_row[0] if pos_row else None
                        
                        if target_pos:
                            # --- FIX: Check current position before attempting to change ---
                            change_needed = True
                            try:
                                pos_element = self.wait.until(EC.visibility_of_element_located((By.ID, "spnPosition")))
                                current_pos_text = pos_element.text
                                if target_pos in current_pos_text:
                                    self.update_status(f"Position for {branch_name} is already active. Skipping change.")
                                    change_needed = False
                                else:
                                    self.update_status(f"Current position does not match target. Changing...")
                            except Exception:
                                self.update_status("Could not verify current position. Proceeding with change...")

                            if change_needed:
                                self.update_status(f"Changing Position for {branch_name}...")
                                
                                # Check for any overlapping alerts
                                try:
                                    self.driver.switch_to.alert.accept()
                                except:
                                    pass

                                # A. Click 'Tools'
                                tools_btn = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//a[contains(@class, 'ui-menubar-link') and .//span[contains(text(), 'Tools')]] | //span[contains(text(), 'Tools')]/parent::a")))
                                try:
                                    tools_btn.click()
                                except:
                                    self.driver.execute_script("arguments[0].click();", tools_btn)
                                time.sleep(1.5)
                                
                                # B. Click 'User Preferences'
                                user_pref_btn = self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(., 'User Preferences')]")))
                                try:
                                    user_pref_btn.click()
                                except:
                                    self.driver.execute_script("arguments[0].click();", user_pref_btn)
                                time.sleep(3)
                                
                                # C. Click 'Change Position'
                                change_pos_btn = self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(., 'Change Position')]")))
                                self.driver.execute_script("arguments[0].click();", change_pos_btn)
                                time.sleep(3)
                                
                                # D. Verify 'Position' Title Header
                                self.update_status("Verifying Position list loaded...")
                                position_title = self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_1_l_Position' and contains(., 'Position')]")))
                                time.sleep(1)
                                
                                # E. Select Target Position in the List
                                self.update_status(f"Selecting Position: {target_pos}...")
                                target_cell = self.wait.until(EC.element_to_be_clickable((By.XPATH, f"//td[@title='{target_pos}' and @aria-roledescription='Position']")))
                                self.driver.execute_script("arguments[0].click();", target_cell)
                                time.sleep(1)
                                
                                # F. Click 'Change Position' Button to Apply
                                self.update_status("Clicking 'Change Position' button to apply...")
                                apply_pos_btn = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//button[@title='Change Position List:Change Position']")))
                                self.driver.execute_script("arguments[0].click();", apply_pos_btn)
                                time.sleep(5) # Naya position apply hone aur page reload hone ka wait
                                
                                # G. Verify Position Changed Successfully
                                self.update_status("Verifying if position changed successfully...")
                                try:
                                    self.wait.until(EC.text_to_be_present_in_element((By.ID, "spnPosition"), target_pos))
                                    self.update_status(f"Position successfully changed to: {target_pos}")
                                except Exception as e:
                                    raise Exception(f"Failed to verify Position change for {branch_name}. Active Position did not match {target_pos}.")
                            
                            # Update last processed branch
                            last_processed_branch = branch_name
                        else:
                            self.update_status(f"Warning: Target Position not found in DB for {branch_name}")
    
                    # --- 4. Extract Mobile Number ---
                    mobile_no = str(row[mobile_col]).strip() if mobile_col else ""
                    if mobile_no.endswith('.0'): mobile_no = mobile_no[:-2]
                    
                    if not mobile_no:
                        self.update_status(f"Skipping Row {index + 1}: Mobile number missing.")
                        if mobile_col: highlight_cell(mobile_col)
                        continue
                        
                    # --- 5. Navigating to Enquiries & Searching ---
                    self.update_status(f"Navigating to Enquiries Tab for Mobile: {mobile_no}...")
                    
                    # A. Click Enquiries Tab (Screen Tab uses sctrl)
                    enquiries_tab = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(., 'Enquiries') and contains(@href, 'sctrl')]")))
                    self.driver.execute_script("arguments[0].click();", enquiries_tab)
                    time.sleep(2)
    
                    # B. Click 'Enquiries Home' link (Second Level View Bar)
                    self.update_status("Navigating to Enquiries Home...")
                    try:
                        enq_home_tab = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(., 'Enquiries Home')]")))
                        self.driver.execute_script("arguments[0].click();", enq_home_tab)
                        time.sleep(2)
                    except:
                        pass

                    # C. Click 'All Enquiries' link
                    self.update_status("Navigating to All Enquiries view...")
                    all_enquiries_link = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//a[text()='All Enquiries']")))
                    self.driver.execute_script("arguments[0].click();", all_enquiries_link)
                    time.sleep(3)
    
                    # D. Click Query button
                    self.update_status("Clicking 'Query' button...")
                    self.click_siebel_button("Opportunities List:Query")
                    time.sleep(2)
    
                    # E. Enter Mobile Number
                    self.update_status(f"Entering mobile number: {mobile_no}...")
                    mobile_input = self.wait.until(EC.element_to_be_clickable((By.NAME, "Key_Contact_Mobile__")))
                    mobile_input.clear()
                    mobile_input.send_keys(mobile_no)
                    time.sleep(1)
    
                    # F. Click Go button
                    self.update_status("Clicking 'Go' button to search...")
                    self.click_siebel_button("Opportunities List:Go")
                    self.wait_for_portal_load()
                    time.sleep(3) # Wait for search results
                        
                    # G. Find Correct Enquiry Row based on Status and Variant
                    self.update_status("Filtering Enquiries by Status and Variant...")
                    found_enquiry = False
                    valid_enquiries = []
                    
                    self.update_status("Verifying 'First Name' and 'Last Name' column headers...")
                    try:
                        self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_1_l_Key_Contact_First_Name' and contains(., 'First Name')]")))
                        self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_1_l_Key_Contact_Last_Name' and contains(., 'Last Name')]")))
                    except Exception as e:
                        self.update_status(f"Warning: Could not verify Name headers: {e}")

                    excel_customer_name = str(row[customer_col]).strip() if customer_col else ""
                    excel_cust_clean = excel_customer_name.upper().replace(" ", "")
                    
                    # Siebel jqGrid rows usually have IDs like 1, 2, 3... (Checking max 15 rows)
                    for r_idx in range(1, 15):
                        try:
                            # Check Sales Cycle (Status)
                            sales_stage_td = self.driver.find_element(By.ID, f"{r_idx}_s_1_l_Sales_Stage")
                            sales_stage = sales_stage_td.get_attribute("title") or sales_stage_td.text
                            sales_stage = str(sales_stage).strip().upper()
                            
                            # Requirement: Status MUST be "ENQUIRY"
                            if sales_stage != "ENQUIRY":
                                continue 
                                
                            # Check Model Variant
                            try:
                                variant_td = self.driver.find_element(By.ID, f"{r_idx}_s_1_l_TMI_Product_Line")
                                variant_text = variant_td.get_attribute("title") or variant_td.text
                            except:
                                try:
                                    variant_input = self.driver.find_element(By.ID, f"{r_idx}_TMI_Product_Line")
                                    variant_text = variant_input.get_attribute("value")
                                except:
                                    variant_text = ""
                                    
                            # Clean text for strict matching (removing spaces)
                            tv_clean = target_variant.upper().replace(" ", "")
                            vt_clean = str(variant_text).strip().upper().replace(" ", "")
                            
                            is_variant_match = False
                            if tv_clean and vt_clean and (tv_clean == vt_clean or tv_clean in vt_clean or vt_clean in tv_clean):
                                is_variant_match = True
                                
                            # Check Customer First Name & Last Name (Ignoring Sequence)
                            is_name_match = False
                            try:
                                fname_td = self.driver.find_element(By.ID, f"{r_idx}_s_1_l_Key_Contact_First_Name")
                                ui_fname = str(fname_td.get_attribute("title") or fname_td.text).strip().upper()
                                
                                lname_td = self.driver.find_element(By.ID, f"{r_idx}_s_1_l_Key_Contact_Last_Name")
                                ui_lname = str(lname_td.get_attribute("title") or lname_td.text).strip().upper()
                                
                                excel_cust_upper = excel_customer_name.upper()
                                
                                match_score = 0
                                if ui_fname and ui_fname in excel_cust_upper:
                                    match_score += 1
                                if ui_lname and ui_lname in excel_cust_upper:
                                    match_score += 1
                                    
                                # Agar First Name ya Last Name me se kuch bhi Excel wale pure naam me mil jaye
                                if match_score >= 1:
                                    is_name_match = True
                            except:
                                pass
                                
                            # Extract Date from Stage 1 (Enquiry) column
                            try:
                                date_td = self.driver.find_element(By.ID, f"{r_idx}_s_1_l_Stage_1_Date")
                                date_text = str(date_td.get_attribute("title") or date_td.text).strip()
                                try:
                                    parsed_date = datetime.strptime(date_text, "%d/%m/%Y %I:%M:%S %p")
                                except ValueError:
                                    parsed_date = datetime.strptime(date_text, "%d/%m/%Y %I:%M %p")
                            except Exception:
                                parsed_date = datetime.max # Fallback to prevent error
                                
                            valid_enquiries.append({
                                "r_idx": r_idx,
                                "variant_match": is_variant_match,
                                "name_match": is_name_match,
                                "date": parsed_date
                            })
                        except Exception:
                            # NoSuchElementException means we have reached the end of the list
                            break
                            
                    if valid_enquiries:
                        # Priority 1: Both Variant and Name match
                        matched_enquiries = [e for e in valid_enquiries if e["variant_match"] and e["name_match"]]
                        
                        # Priority 2: Only Variant matches
                        if not matched_enquiries:
                            matched_enquiries = [e for e in valid_enquiries if e["variant_match"]]
                        
                        is_exact_match = False
                        if matched_enquiries:
                            target_row = matched_enquiries[0]["r_idx"]
                            self.update_status("Matched Enquiry found by Model Variant & Customer Name.")
                            is_exact_match = True
                        else:
                            oldest_enq = min(valid_enquiries, key=lambda x: x["date"])
                            target_row = oldest_enq["r_idx"]
                            self.update_status("Variant not matched. Selected Oldest Enquiry by Date.")
                            is_exact_match = False
                            
                        # --- VERIFY CATEGORY, MODEL NAME, AND VARIANT FROM GRID ---
                        self.update_status("Verifying Model Details in the grid...")
                        needs_correction = False
                        try:
                            # 1. Read Model Category
                            cat_td = self.driver.find_element(By.ID, f"{target_row}_s_1_l_TMI_LOB")
                            ui_category = str(cat_td.get_attribute("title") or cat_td.text).strip().upper()
                            
                            # 2. Read Model Name (Parent_Product_Line)
                            model_td = self.driver.find_element(By.ID, f"{target_row}_s_1_l_TMI_Parent_Product_Line")
                            ui_model = str(model_td.get_attribute("title") or model_td.text).strip().upper()
                            
                            # 3. Read Model Variant (TMI_Product_Line)
                            variant_td = self.driver.find_element(By.ID, f"{target_row}_s_1_l_TMI_Product_Line")
                            ui_variant = str(variant_td.get_attribute("title") or variant_td.text).strip().upper()
                            
                            # Database Values (Software Data)
                            db_category = target_category.strip().upper()
                            db_model = target_model.strip().upper()
                            db_variant = target_variant.strip().upper()
                            
                            self.update_status(f"Portal Data -> Category: '{ui_category}', Model: '{ui_model}', Variant: '{ui_variant}'")
                            self.update_status(f"Software Data -> Category: '{db_category}', Model: '{db_model}', Variant: '{db_variant}'")
                            
                            if ui_category != db_category or ui_model != db_model or ui_variant != db_variant:
                                needs_correction = True
                                
                            if not needs_correction:
                                self.update_status("Verification Successful: All Model details match perfectly.")
                            else:
                                self.update_status("Verification Failed: Model details mismatch detected. Will update later.")
                                
                        except Exception as e:
                            self.update_status(f"Warning: Could not read grid model details: {e}")
                            if not is_exact_match:
                                needs_correction = True
    
                        enq_link = self.driver.find_element(By.XPATH, f"//td[@id='{target_row}_s_1_l_Name']//a")
                        self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", enq_link)
                        time.sleep(0.5)
                        
                        # --- EXTRACT AND SAVE EXISTING ENQUIRY DETAILS ---
                        try:
                            # Verify Stage 1 (Enquiry) Title
                            self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[contains(@id, 'jqgh_s_') and contains(@id, '_l_Stage_1_Date') and contains(., 'Stage 1 (Enquiry)')]")))
                            
                            existing_enq_no = enq_link.text.strip()
                            if not existing_enq_no:
                                existing_enq_no = enq_link.get_attribute("textContent").strip()
                                
                            stage1_elem = self.driver.find_element(By.XPATH, f"//td[starts-with(@id, '{target_row}_') and contains(@id, '_l_Stage_1_Date') and @aria-roledescription='Stage 1 (Enquiry)']")
                            existing_stage1_date = stage1_elem.get_attribute("title")
                            if not existing_stage1_date:
                                existing_stage1_date = stage1_elem.text.strip()
                                
                            if existing_enq_no:
                                self.update_status(f"Found Existing Enquiry Number: {existing_enq_no} | Date: {existing_stage1_date}")
                                df.at[index, "Enquiry No"] = existing_enq_no
                                df.at[index, "Stage 1 (Enquiry)"] = existing_stage1_date
                                if file_path:
                                    try:
                                        import openpyxl
                                        wb = openpyxl.load_workbook(file_path)
                                        ws = wb.active
                                        c_enq = df.columns.get_loc("Enquiry No") + 1
                                        c_date = df.columns.get_loc("Stage 1 (Enquiry)") + 1
                                        r_idx = index + 2
                                        ws.cell(row=r_idx, column=c_enq, value=existing_enq_no)
                                        ws.cell(row=r_idx, column=c_date, value=existing_stage1_date)
                                        wb.save(file_path)
                                        self.update_status("Existing Enquiry No & Date saved to Excel.")
                                    except Exception as ex:
                                        try: df.to_excel(file_path, index=False)
                                        except: pass
                                        self.update_status(f"Warning: Could not save to Excel (file might be open): {ex}")
                        except Exception as e:
                            self.update_status(f"Warning: Could not read or save existing Enquiry Details: {e}")

                        self.driver.execute_script("arguments[0].click();", enq_link)
                        found_enquiry = True
                        
                        self.wait_for_portal_load()
                        self.update_status("Loading Enquiry details...")
                        time.sleep(3) # अब सिर्फ 3 सेकंड का इंतज़ार
                        
                        self.update_status("Verifying navigation to First Level Enquiries, Second Level Enquiries List & Third Level MTOC#...")
                        try:
                            # Verify First Level View Bar 'Enquiries' (with icon) and Second Level 'Enquiries List'
                            self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(@href, 'sctrl') and contains(., 'Enquiries') and .//img[contains(@src, 'opportunities_icon')]]")))
                            self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(@href, 'sctrl') and contains(., 'Enquiries List')]")))
                            
                            # Verify Third Level View Bar 'MTOC#'
                            self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='MTOC#' and contains(@href, 'vctrl')]")))
                            
                            self.update_status("Navigation Verified: Successfully reached Enquiries List & MTOC# view.")
                        except Exception as e:
                            self.update_status(f"Warning: Could not verify Enquiry tabs: {e}")

                        # Page load hone ke baad turant aur perfectly scroll up (top par) karna
                        self.driver.execute_script("""
                            window.scrollTo(0, 0);
                            var view = document.getElementById('_sweview'); if(view) view.scrollTop = 0;
                            var content = document.getElementById('_swecontent'); if(content) content.scrollTop = 0;
                        """)
                        try:
                            self.driver.find_element(By.TAG_NAME, 'body').send_keys(Keys.HOME)
                        except:
                            pass
                        time.sleep(1)

                        # --- 5.5 CORRECT MODEL DETAILS IF NEEDED ---
                        if needs_correction:
                            self.update_status("Correcting Model Details in Enquiry...")
                            try:
                                # A. Update Model Category (Using name='s_1_1_13_0' as provided)
                                if target_category:
                                    cat_input = self.wait.until(EC.element_to_be_clickable((By.NAME, "s_1_1_13_0")))
                                    cat_input.clear()
                                    cat_input.send_keys(target_category)
                                    # TAB press करने से Siebel autocomplete लिस्ट से वैल्यू खुद उठा लेता है
                                    cat_input.send_keys(Keys.TAB) 
                                    time.sleep(1)

                                # B. Update Model Name
                                if target_model:
                                    try:
                                        model_input = self.wait.until(EC.element_to_be_clickable((By.NAME, "s_1_1_14_0")))
                                        model_input.clear()
                                        model_input.send_keys(target_model)
                                        model_input.send_keys(Keys.TAB)
                                        time.sleep(1)
                                    except Exception as e:
                                        self.update_status(f"Warning: Could not update Model Name: {e}")

                                # C. Update Model Variant
                                if target_variant:
                                    try:
                                        variant_input = self.wait.until(EC.element_to_be_clickable((By.NAME, "s_1_1_15_0")))
                                        variant_input.clear()
                                        variant_input.send_keys(target_variant)
                                        variant_input.send_keys(Keys.TAB)
                                        time.sleep(1)
                                    except Exception as e:
                                        self.update_status(f"Warning: Could not update Model Variant: {e}")
                                        
                                # D. Save the changes (Ctrl + S)
                                try:
                                    cat_input.send_keys(Keys.CONTROL, 's')
                                    time.sleep(2)
                                    self.update_status("Model details corrected and saved successfully.")
                                except:
                                    pass
                            except Exception as e:
                                self.update_status(f"Failed to correct Model details: {e}")
                                
                        # --- 6. SET PURCHASE TYPE (CASH / FINANCE) AND FINANCIER ---
                        finance_val = str(row[finance_col]).strip() if finance_col else ""
                        if finance_val.lower() in ['nan', 'nat', 'none', 'null']:
                            finance_val = ""
                        purchase_type = "FINANCE" if finance_val else "CASH"
                        
                        target_finance_name = "Others"
                        if purchase_type == "FINANCE" and finance_val:
                            cursor.execute("SELECT FinanceName FROM Finance WHERE FinanceName = %s", (finance_val,))
                            f_row = cursor.fetchone()
                            if f_row:
                                target_finance_name = f_row[0]

                        self.update_status(f"Setting Purchase Type to: {purchase_type}...")
                        try:
                            purch_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_1_1_11_0")))
                            
                            # Read current value from the input field (Safely)
                            current_value = purch_input.get_attribute("value")
                            if not current_value:
                                current_value = purch_input.get_attribute("title")
                            if not current_value:
                                current_value = self.driver.execute_script("return arguments[0].value;", purch_input)
                            if not current_value:
                                current_value = ""
                            
                            # Compare with target purchase_type to avoid re-typing and making it blank
                            if str(current_value).strip().upper() != purchase_type.upper():
                                self.update_status(f"Purchase type is '{current_value}', changing to '{purchase_type}'...")
                                # Option text banayenge (Cash ya Finance) aur click karenge
                                option_text = "Cash" if purchase_type == "CASH" else "Finance"
                                
                                for attempt in range(3):
                                    # Pehle input par click karke focus layenge
                                    purch_input.click()
                                    time.sleep(0.2)
                                    
                                    # Type karne ke bajay Dropdown Icon par click karke list me se select karenge
                                    purch_icon = self.wait.until(EC.element_to_be_clickable((By.ID, "s_1_1_11_0_icon")))
                                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", purch_icon)
                                    time.sleep(0.2)
                                    # Siebel me icon par direct human click karna jyada reliable hota hai
                                    try:
                                        purch_icon.click()
                                    except:
                                        self.driver.execute_script("arguments[0].click();", purch_icon)
                                    time.sleep(0.8) # Dropdown open hone ka wait (fast)
                                    
                                    # Sabse pehle rigidly open/visible list me dhoondhenge
                                    xpath_visible = f"//ul[contains(@class, 'ui-autocomplete') and contains(@style, 'display: block')]//div[text()='{option_text}']"
                                    try:
                                        opt = self.driver.find_element(By.XPATH, xpath_visible)
                                        try:
                                            opt.click()
                                        except:
                                            self.driver.execute_script("arguments[0].click();", opt)
                                    except:
                                        # Fallback: saare options nikal kar aakhri wale ko click karna
                                        options = self.driver.find_elements(By.XPATH, f"//div[contains(@class, 'ui-menu-item-wrapper') and text()='{option_text}']")
                                        if options:
                                            try:
                                                options[-1].click()
                                            except:
                                                self.driver.execute_script("arguments[0].click();", options[-1])
                                            
                                    time.sleep(1) # Option click hone ke baad wait (fast)
                                    
                                    # Tab press karna taki Siebel ka internal change event trigger ho jaye
                                    try:
                                        purch_input.send_keys(Keys.TAB)
                                    except:
                                        pass
                                    time.sleep(0.5)
                                    
                                    # VALIDATION: Check if value actually changed
                                    check_val = purch_input.get_attribute("value")
                                    if not check_val:
                                        check_val = purch_input.get_attribute("title")
                                    if not check_val:
                                        check_val = self.driver.execute_script("return arguments[0].value;", purch_input)
                                    if not check_val:
                                        check_val = ""
                                        
                                    if check_val.strip().upper() == purchase_type.upper():
                                        self.update_status(f"Successfully verified Purchase Type: {option_text}")
                                        break
                                    else:
                                        self.update_status(f"Dropdown click missed. Retrying {option_text} ({attempt+1}/3)...")
                                        time.sleep(1)
                                else:
                                    # Agar 3 baar me set nahi hua, toh Automation wahi Pause kar do
                                    self.update_status(f"Action Required: Please set '{option_text}' manually.")
                                    self.pause_automation()
                                    while getattr(self, 'is_paused', False):
                                        self.sync_browser_controls(f"⏸️ Set '{option_text}' manually & click Play")
                                        time.sleep(1)
                                        # --- FIX: Browser Play button se resume karo ---
                                        try:
                                            browser_state = self.driver.execute_script("return window.hiRiseAutomationState ? window.hiRiseAutomationState.action : sessionStorage.getItem('hiRiseState');")
                                            if browser_state == 'running':
                                                self.is_paused = False
                                        except:
                                            pass
                                        if getattr(self, 'cancel_requested', False):
                                            break
                                    if getattr(self, 'cancel_requested', False):
                                        raise Exception("Automation stopped by user during manual intervention.")
                            else:
                                self.update_status("Purchase type is already correct. Skipping.")
                                time.sleep(0.5)
                            
                            # --- FINANCIER SELECTION LOGIC ---
                            if purchase_type == "FINANCE":
                                financier_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_1_1_32_0")))
                                current_financier = financier_input.get_attribute("value")
                                if not current_financier:
                                    current_financier = self.driver.execute_script("return arguments[0].value;", financier_input)
                                    
                                if str(current_financier).strip().upper() != target_finance_name.upper():
                                    self.update_status(f"Selecting Financier: {target_finance_name}...")
                                    # Click on Financier Pick Icon
                                    finance_icon = self.wait.until(EC.element_to_be_clickable((By.ID, "s_1_1_32_0_icon")))
                                    self.driver.execute_script("arguments[0].click();", finance_icon)
                                    time.sleep(2) # Wait for popup window to load (fast)
                                    
                                    finance_found = False
                                    for _ in range(15): # Max 15 pages check to prevent infinite loop
                                        try:
                                            # Check if Finance name is available in current list
                                            finance_cell = self.driver.find_element(By.XPATH, f"//td[@aria-roledescription='Name' and @title='{target_finance_name}']")
                                            self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", finance_cell)
                                            time.sleep(0.2)
                                            
                                            # Click to select the Finance Name
                                            self.driver.execute_script("arguments[0].click();", finance_cell)
                                            time.sleep(0.5)
                                            
                                            # Try to click OK button to confirm selection in the popup window (if it exists)
                                            try:
                                                ok_btn = self.driver.find_element(By.XPATH, "//button[contains(@title, 'OK') or @title='Pick Financier:OK']")
                                                self.driver.execute_script("arguments[0].click();", ok_btn)
                                                time.sleep(1)
                                            except:
                                                pass # Assuming Single/Double Click was enough
                                                
                                            finance_found = True
                                            break
                                        except:
                                            # If not found on this page, click Next Record Set (Arrow Right)
                                            try:
                                                next_btn = self.driver.find_element(By.XPATH, "//span[contains(@class, 'ui-icon-seek-next')]")
                                                if "ui-state-disabled" in next_btn.get_attribute("class"):
                                                    break # Reached the last page
                                                self.driver.execute_script("arguments[0].click();", next_btn)
                                                time.sleep(1) # Wait for next page to load (fast)
                                            except:
                                                break # Next button not found
                                                
                                    if not finance_found:
                                        self.update_status(f"Warning: Could not find Financier '{target_finance_name}' in the list.")
                                        try:
                                            # Try closing the popup if record not found
                                            cancel_btn = self.driver.find_element(By.XPATH, "//button[contains(@title, 'Cancel')]")
                                            self.driver.execute_script("arguments[0].click();", cancel_btn)
                                            time.sleep(1)
                                        except:
                                            pass
                                else:
                                    self.update_status(f"Financier '{target_finance_name}' is already selected. Skipping.")
                                    time.sleep(0.5)
                                        
                                # --- SELECT COUNTER SALE ---
                                try:
                                    counter_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_1_1_42_0")))
                                    current_counter_val = counter_input.get_attribute("value")
                                    if not current_counter_val:
                                        current_counter_val = counter_input.get_attribute("title")
                                    if not current_counter_val:
                                        current_counter_val = self.driver.execute_script("return arguments[0].value;", counter_input)
                                    if not current_counter_val:
                                        current_counter_val = ""
                                        
                                    if str(current_counter_val).strip().upper() != "COUNTER SALE":
                                        self.update_status("Selecting 'Counter Sale'...")
                                        
                                        for c_attempt in range(3):
                                            counter_input.click()
                                            time.sleep(0.2)
                                            
                                            counter_icon = self.wait.until(EC.element_to_be_clickable((By.ID, "s_1_1_42_0_icon")))
                                            self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", counter_icon)
                                            time.sleep(0.2)
                                            try:
                                                counter_icon.click()
                                            except:
                                                self.driver.execute_script("arguments[0].click();", counter_icon)
                                            time.sleep(0.8) # Dropdown open wait (fast)
                                            
                                            c_xpath_visible = "//ul[contains(@class, 'ui-autocomplete') and contains(@style, 'display: block')]//div[text()='Counter Sale']"
                                            try:
                                                c_opt = self.driver.find_element(By.XPATH, c_xpath_visible)
                                                try:
                                                    c_opt.click()
                                                except:
                                                    self.driver.execute_script("arguments[0].click();", c_opt)
                                            except:
                                                c_opts = self.driver.find_elements(By.XPATH, "//div[contains(@class, 'ui-menu-item-wrapper') and text()='Counter Sale']")
                                                if c_opts:
                                                    try:
                                                        c_opts[-1].click()
                                                    except:
                                                        self.driver.execute_script("arguments[0].click();", c_opts[-1])
                                                    
                                            time.sleep(1) # Option click wait (fast)
                                            
                                            # Validation for Counter Sale
                                            c_check = counter_input.get_attribute("value")
                                            if not c_check:
                                                c_check = counter_input.get_attribute("title")
                                            if not c_check:
                                                c_check = self.driver.execute_script("return arguments[0].value;", counter_input)
                                            if not c_check:
                                                c_check = ""
                                                
                                            if c_check.strip().upper() == "COUNTER SALE":
                                                self.update_status("Successfully verified 'Counter Sale'.")
                                                break
                                            else:
                                                self.update_status(f"Dropdown click missed. Retrying Counter Sale ({c_attempt+1}/3)...")
                                                time.sleep(1)
                                        else:
                                            # Agar Counter Sale bhi set nahi hua toh wahi Pause kar do
                                            self.update_status("Action Required: Please set 'Counter Sale' manually.")
                                            self.pause_automation()
                                            while getattr(self, 'is_paused', False):
                                                self.sync_browser_controls("⏸️ Set 'Counter Sale' manually & click Play")
                                                time.sleep(1)
                                                # --- FIX: Browser Play button se resume karo ---
                                                try:
                                                    browser_state = self.driver.execute_script("return window.hiRiseAutomationState ? window.hiRiseAutomationState.action : sessionStorage.getItem('hiRiseState');")
                                                    if browser_state == 'running':
                                                        self.is_paused = False
                                                except:
                                                    pass
                                                if getattr(self, 'cancel_requested', False):
                                                    break
                                            if getattr(self, 'cancel_requested', False):
                                                raise Exception("Automation stopped by user during manual intervention.")
                                    else:
                                        self.update_status("'Counter Sale' is already selected. Skipping.")
                                        time.sleep(0.5)
                                        
                                    # Save record immediately on Counter Sale field without pressing TAB
                                    counter_input.send_keys(Keys.CONTROL, 's')
                                    time.sleep(1)

                                    # Scroll Down after saving
                                    self.update_status("Scrolling down...")
                                    self.driver.execute_script("""
                                        window.scrollTo(0, document.body.scrollHeight || document.documentElement.scrollHeight);
                                        var view = document.getElementById('_sweview'); if(view) view.scrollTop = view.scrollHeight;
                                        var content = document.getElementById('_swecontent'); if(content) content.scrollTop = content.scrollHeight;
                                    """)
                                    try:
                                        self.driver.find_element(By.TAG_NAME, 'body').send_keys(Keys.PAGE_DOWN)
                                    except:
                                        pass
                                    time.sleep(1)
                                except Exception as e:
                                    self.update_status(f"Warning: Could not select Counter Sale: {e}")
                                    purch_input.send_keys(Keys.CONTROL, 's')
                                    time.sleep(1.5)
                            else:
                                # Save the changes for CASH
                                purch_input.send_keys(Keys.CONTROL, 's')
                                time.sleep(1)
                                
                                # Scroll Down after saving for CASH
                                self.update_status("Scrolling down...")
                                self.driver.execute_script("""
                                    window.scrollTo(0, document.body.scrollHeight || document.documentElement.scrollHeight);
                                    var view = document.getElementById('_sweview'); if(view) view.scrollTop = view.scrollHeight;
                                    var content = document.getElementById('_swecontent'); if(content) content.scrollTop = content.scrollHeight;
                                """)
                                try:
                                    self.driver.find_element(By.TAG_NAME, 'body').send_keys(Keys.PAGE_DOWN)
                                except:
                                    pass
                                time.sleep(1)
                        except Exception as e:
                            self.update_status(f"Warning: Could not set Purchase Type / Financier: {e}")
    
                        # --- 7. VERIFY AND UPDATE MTOC ---
                        if target_mtoc:
                            self.update_status(f"Verifying MTOC for Frame: {frame_no}...")
                            try:
                                # Verify MTOC column header is present first
                                self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_2_l_Product' and contains(., 'MTOC')]")))
                                
                                # --- Activate MTOC cell by clicking on empty space (avoiding hyperlink) ---
                                self.update_status("Activating MTOC cell...")
                                mtoc_td = self.wait.until(EC.presence_of_element_located((By.XPATH, "//td[contains(@id, '_s_2_l_Product') and @aria-roledescription='MTOC']")))
                                self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", mtoc_td)
                                time.sleep(0.5)
                                
                                # ActionChains ka use karke cell ke ekdum right side (khali jagah) par click karna
                                actions = ActionChains(self.driver)
                                x_offset = (mtoc_td.size['width'] / 2) - 15  # Center se 15 pixel right ki taraf
                                actions.move_to_element_with_offset(mtoc_td, x_offset, 0).click().perform()
                                time.sleep(1)
                                
                                mtoc_input = self.wait.until(EC.presence_of_element_located((By.XPATH, "//input[@name='Product' and contains(@class, 's_2_2_32_0')]")))
                                current_mtoc = mtoc_input.get_attribute("value")
                                if not current_mtoc: current_mtoc = mtoc_input.get_attribute("title")
                                if not current_mtoc: current_mtoc = self.driver.execute_script("return arguments[0].value;", mtoc_input)
                                current_mtoc = str(current_mtoc).strip().upper() if current_mtoc else ""
                                target_mtoc_upper = str(target_mtoc).strip().upper()
                                
                                if current_mtoc == target_mtoc_upper:
                                    self.update_status(f"Successfully verified MTOC: {target_mtoc_upper}")
                                else:
                                    self.update_status(f"MTOC mismatch. Changing from '{current_mtoc}' to '{target_mtoc_upper}'...")
                                    
                                    # Click Pick Icon
                                    mtoc_icon = self.wait.until(EC.element_to_be_clickable((By.ID, "s_2_2_32_0_icon")))
                                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", mtoc_icon)
                                    time.sleep(0.5)
                                    self.driver.execute_script("arguments[0].click();", mtoc_icon)
                                    time.sleep(2) # Wait for Pick Product popup
                                    
                                    # Verify Popup MTOC Title (Dynamic XPath for s_3, s_4, etc.)
                                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[contains(@id, 'jqgh_s_') and contains(@id, '_l_Name') and contains(., 'MTOC')]")))
                                    time.sleep(1) # Wait for grid data to load
                                    
                                    # Search and select MTOC in popup
                                    mtoc_cell_xpath = f"//td[@title='{target_mtoc_upper}' and @aria-roledescription='MTOC']"
                                    mtoc_found = False
                                    
                                    try:
                                        mtoc_cell = self.driver.find_element(By.XPATH, mtoc_cell_xpath)
                                        self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", mtoc_cell)
                                        time.sleep(0.2)
                                        self.driver.execute_script("arguments[0].click();", mtoc_cell)
                                        time.sleep(0.5)
                                        mtoc_found = True
                                    except:
                                        pass
                                                
                                    if mtoc_found:
                                        # Click OK
                                        ok_btn = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//button[@title='Pick Product List:OK']")))
                                        self.driver.execute_script("arguments[0].click();", ok_btn)
                                        time.sleep(2) # Wait for popup to close
                                        
                                        # Verify Again
                                        mtoc_input = self.wait.until(EC.presence_of_element_located((By.XPATH, "//input[@name='Product' and contains(@class, 's_2_2_32_0')]")))
                                        check_mtoc = mtoc_input.get_attribute("value")
                                        if not check_mtoc: check_mtoc = mtoc_input.get_attribute("title")
                                        if not check_mtoc: check_mtoc = self.driver.execute_script("return arguments[0].value;", mtoc_input)
                                        check_mtoc = str(check_mtoc).strip().upper() if check_mtoc else ""
                                        
                                        if check_mtoc == target_mtoc_upper:
                                            self.update_status(f"Successfully verified MTOC: {target_mtoc_upper}")
                                        else:
                                            raise Exception(f"Failed to verify MTOC after update. Found: '{check_mtoc}'")
                                    else:
                                        raise Exception(f"MTOC '{target_mtoc_upper}' not found in the list.")
                            except Exception as e:
                                raise Exception(f"MTOC Verification Error: {e}")

                        # --- 8. VERIFY MTOC DESCRIPTION ---
                        if target_desc:
                            self.update_status(f"Verifying MTOC Description for Frame: {frame_no}...")
                            try:
                                # Verify MTOC Description Title Header
                                self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_2_l_TMI_Product_Description' and contains(., 'MTOC Description')]")))
                                
                                # Find Description Cell
                                desc_td = self.wait.until(EC.presence_of_element_located((By.XPATH, "//td[contains(@id, '_s_2_l_TMI_Product_Description') and @aria-roledescription='MTOC Description']")))
                                self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", desc_td)
                                
                                target_desc_upper = str(target_desc).strip().upper()
                                current_desc = ""
                                
                                # Retry loop (AJAX might take a moment to fetch Description if MTOC was just changed)
                                for _ in range(6):
                                    current_desc = desc_td.get_attribute("title")
                                    if not current_desc:
                                        current_desc = desc_td.text
                                    current_desc = str(current_desc).strip().upper()
                                    
                                    if current_desc == target_desc_upper:
                                        break
                                    time.sleep(0.5)
                                    
                                if current_desc == target_desc_upper:
                                    self.update_status(f"Successfully verified Description Name: {target_desc_upper}")
                                else:
                                    self.update_status(f"Warning: Description mismatch. Expected: '{target_desc_upper}', Found: '{current_desc}'")
                            except Exception as e:
                                self.update_status(f"Warning: MTOC Description Verification Error: {e}")

                        # --- 9. VERIFY AND UPDATE CUSTOMER MOBILE NUMBER ---
                        if mobile_no:
                            self.update_status("Navigating to Customer tab...")
                            try:
                                # Use 'vctrl' in href to specifically target Third Level View Bar and ignore First Level View Bar
                                cust_tab = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='Customer' and contains(@href, 'vctrl')]")))
                                self.driver.execute_script("arguments[0].click();", cust_tab)
                                time.sleep(2) # Tab load hone ka wait
                                
                                # Verify Mobile Phone # Title Header
                                self.update_status(f"Verifying Customer Mobile Number: {mobile_no}...")
                                self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_1_l_Cellular_Phone__' and contains(., 'Mobile Phone #')]")))
                                
                                # Activate Cell
                                mobile_td = self.wait.until(EC.presence_of_element_located((By.XPATH, "//td[contains(@id, '_s_1_l_Cellular_Phone__') and @aria-roledescription='Mobile Phone #']")))
                                self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", mobile_td)
                                time.sleep(0.5)
                                
                                try:
                                    mobile_td.click()
                                except:
                                    self.driver.execute_script("arguments[0].click();", mobile_td)
                                time.sleep(1)
                                
                                mobile_input = self.wait.until(EC.presence_of_element_located((By.NAME, "Cellular_Phone__")))
                                current_mobile = mobile_input.get_attribute("value")
                                if not current_mobile: current_mobile = mobile_input.get_attribute("title")
                                if not current_mobile: current_mobile = self.driver.execute_script("return arguments[0].value;", mobile_input)
                                    
                                current_mobile = str(current_mobile).strip()
                                target_mobile = str(mobile_no).strip()
                                
                                if current_mobile == target_mobile:
                                    self.update_status(f"Successfully verified Mobile Number: {target_mobile}")
                                else:
                                    self.update_status(f"Mobile mismatch. Changing from '{current_mobile}' to '{target_mobile}'...")
                                    mobile_input.click()
                                    time.sleep(0.2)
                                    mobile_input.send_keys(Keys.CONTROL, 'a')
                                    time.sleep(0.2)
                                    mobile_input.send_keys(Keys.BACKSPACE)
                                    time.sleep(0.2)
                                    mobile_input.send_keys(target_mobile)
                                    mobile_input.send_keys(Keys.TAB)
                                    time.sleep(0.5)
                                    
                                    # Save changes
                                    mobile_input.send_keys(Keys.CONTROL, 's')
                                    time.sleep(1.5)
                                    self.update_status(f"Successfully verified and updated Mobile Number: {target_mobile}")
                                    
                            except Exception as e:
                                self.update_status(f"Warning: Customer Mobile Verification Error: {e}")

                        # --- 10. VERIFY 'FIRST NAME' TITLE AND CLICK HYPERLINK ---
                        self.update_status("Verifying 'First Name' column...")
                        try:
                            # Verify First Name Title Header
                            self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='jqgh_s_1_l_First_Name' and contains(., 'First Name')]")))
                            
                            # Find First Name Hyperlink in the grid
                            first_name_link = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//td[contains(@id, '_s_1_l_First_Name') and @aria-roledescription='First Name']//a")))
                            self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", first_name_link)
                            time.sleep(0.5)
                            
                            # Click the hyperlink
                            self.update_status("Clicking Customer First Name hyperlink...")
                            self.driver.execute_script("arguments[0].click();", first_name_link)
                            self.wait_for_portal_load()
                            time.sleep(3) # Wait for customer details page to load
                            
                            # Verify we have landed on the Customer Page
                            self.update_status("Verifying Customer page loaded...")
                            self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='Customer']")))
                            
                            # --- 11. FILL CUSTOMER NAME FROM EXCEL ---
                            customer_name_excel = str(row[customer_col]).strip() if customer_col else ""
                            if customer_name_excel:
                                self.update_status("Auto-filling First Name and Clearing Last Name...")
                                try:
                                    # First Name (s_2_1_71_0) ko clear karke Excel wala naam paste karna
                                    first_name_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_2_1_71_0")))
                                    first_name_input.click()
                                    time.sleep(0.2)
                                    first_name_input.clear()
                                    self.driver.execute_script("arguments[0].value = '';", first_name_input)
                                    first_name_input.send_keys(Keys.CONTROL, 'a')
                                    first_name_input.send_keys(Keys.BACKSPACE)
                                    time.sleep(0.2)
                                    first_name_input.send_keys(customer_name_excel)
                                    time.sleep(0.5)
                                    
                                    # Last Name (s_2_1_68_0) ko clear karna
                                    last_name_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_2_1_68_0")))
                                    last_name_input.click()
                                    time.sleep(0.2)
                                    last_name_input.clear()
                                    self.driver.execute_script("arguments[0].value = '';", last_name_input)
                                    last_name_input.send_keys(Keys.CONTROL, 'a')
                                    last_name_input.send_keys(Keys.BACKSPACE)
                                    time.sleep(0.2)
                                except Exception as e:
                                    self.update_status(f"Warning: Auto-fill name failed: {e}")
                                
                            # --- 12. FILL ADDRESS 1, ADDRESS 2 AND LOCATION ---
                            addr1_val = str(row[addr1_col]).strip() if addr1_col else ""
                            if addr1_val.lower() == 'nan': addr1_val = ""
                            
                            addr2_val = str(row[addr2_col]).strip() if addr2_col else ""
                            if addr2_val.lower() == 'nan': addr2_val = ""
                            
                            loc_val = str(row[loc_col]).strip() if loc_col else ""
                            if loc_val.lower() == 'nan': loc_val = ""
                            
                            pin_val = str(row[pin_col]).strip() if pin_col else ""
                            if pin_val.lower() == 'nan': pin_val = ""
                            if pin_val.endswith('.0'): pin_val = pin_val[:-2]

                            if addr1_val:
                                self.update_status("Auto-filling Address 1...")
                                try:
                                    addr1_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_2_1_5_0")))
                                    addr1_input.click()
                                    time.sleep(0.2)
                                    addr1_input.clear()
                                    self.driver.execute_script("arguments[0].value = '';", addr1_input)
                                    addr1_input.send_keys(Keys.CONTROL, 'a')
                                    addr1_input.send_keys(Keys.BACKSPACE)
                                    time.sleep(0.2)
                                    addr1_input.send_keys(addr1_val)
                                    time.sleep(0.2)
                                except Exception as e:
                                    self.update_status(f"Warning: Auto-fill Address 1 failed: {e}")

                            combined_addr2 = addr2_val
                            if loc_val:
                                combined_addr2 = f"{addr2_val} {loc_val}".strip()
                            
                            if combined_addr2:
                                self.update_status("Auto-filling Address 2 & Location...")
                                try:
                                    addr2_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_2_1_6_0")))
                                    addr2_input.click()
                                    time.sleep(0.2)
                                    addr2_input.clear()
                                    self.driver.execute_script("arguments[0].value = '';", addr2_input)
                                    addr2_input.send_keys(Keys.CONTROL, 'a')
                                    addr2_input.send_keys(Keys.BACKSPACE)
                                    time.sleep(0.2)
                                    addr2_input.send_keys(combined_addr2)
                                    time.sleep(0.2)
                                except Exception as e:
                                    self.update_status(f"Warning: Auto-fill Address 2 failed: {e}")

                            # --- 12.5 FILL STATE (DEFAULT GUJARAT) ---
                            self.update_status("Verifying and selecting State (Gujarat)...")
                            try:
                                self.set_siebel_dropdown("s_2_1_67_0", "Gujarat")
                            except Exception as e:
                                self.update_status(f"Warning: Auto-fill State failed: {e}")

                            # --- 13. PIN CODE VERIFICATION & AUTO-FILL ---
                            self.update_status("Verifying Pin Code...")
                            if len(pin_val) != 6 or not pin_val.isdigit():
                                self.update_status("Invalid Pin Code format. Showing error popup...")
                                if pin_col: highlight_cell(pin_col)
                                # Chrome me error message show karna
                                self.driver.execute_script("alert('Invalid Pin Code. Please enter the correct Pin Code manually.');")
                                
                                # Jab tak user OK click na kare tab tak wait karna
                                try:
                                    WebDriverWait(self.driver, 300).until(EC.alert_is_present())
                                    while True:
                                        try:
                                            self.driver.switch_to.alert.text
                                            time.sleep(1)
                                        except:
                                            break # Alert OK ho gaya
                                except:
                                    pass
                                    
                                # Automation Pause karna taki manually form fill kar sake
                                self.pause_automation()
                            else:
                                self.update_status("Auto-filling 6-digit Pin Code...")
                                for attempt in range(2): # 2 attempts loop (1st try + 1 retry)
                                    try:
                                        pin_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_2_1_66_0")))
                                        
                                        # Agar pehle se koi Pin Code bhara hua ho, usko detect karke completely remove karna
                                        existing_pin = pin_input.get_attribute("value") or ""
                                        existing_pin = existing_pin.strip()
                                        if existing_pin:
                                            self.update_status(f"Existing Pin Code '{existing_pin}' found. Removing and replacing with Excel Pin Code: {pin_val}...")
                                        else:
                                            self.update_status(f"Entering Excel Pin Code: {pin_val}...")
                                        
                                        # 1. Click to focus
                                        pin_input.click()
                                        time.sleep(0.2)
                                        
                                        # 2. Complete clear (Selenium clear + JavaScript DOM wipe + Keystrokes)
                                        try:
                                            pin_input.clear()
                                        except:
                                            pass
                                        
                                        self.driver.execute_script("""
                                            var el = arguments[0];
                                            el.value = '';
                                            el.dispatchEvent(new Event('input', { bubbles: true }));
                                            el.dispatchEvent(new Event('change', { bubbles: true }));
                                        """, pin_input)
                                        time.sleep(0.1)
                                        
                                        pin_input.send_keys(Keys.CONTROL, 'a')
                                        pin_input.send_keys(Keys.BACKSPACE)
                                        pin_input.send_keys(Keys.END)
                                        for _ in range(12):
                                            pin_input.send_keys(Keys.BACKSPACE)
                                        pin_input.send_keys(Keys.HOME)
                                        for _ in range(12):
                                            pin_input.send_keys(Keys.DELETE)
                                        time.sleep(0.1)
                                        
                                        # 3. Enter Excel Pin Code
                                        pin_input.send_keys(pin_val)
                                        time.sleep(0.2)
                                        
                                        # TAB press karna taki Siebel pin code verify kare (Popup generate ho sakta he)
                                        pin_input.send_keys(Keys.TAB)
                                        time.sleep(2) # Popup aane ka wait
                                        
                                        popup_detected = False
                                        alert_text = ""
                                        
                                        try:
                                            WebDriverWait(self.driver, 1.5).until(EC.alert_is_present())
                                            alert = self.driver.switch_to.alert
                                            alert_text = alert.text
                                            alert.accept() # Alert me OK click karna
                                            popup_detected = True
                                            time.sleep(1)
                                        except:
                                            pass
                                            
                                        if not popup_detected:
                                            try:
                                                dialogs = self.driver.find_elements(By.XPATH, "//div[contains(@class, 'ui-dialog') and contains(@style, 'display: block')]")
                                                if dialogs:
                                                    popup_detected = True
                                                    # HTML dialog me OK/Close click karna
                                                    for btn in self.driver.find_elements(By.XPATH, "//div[contains(@class, 'ui-dialog') and contains(@style, 'display: block')]//button[contains(., 'OK') or contains(., 'Close')]"):
                                                        try:
                                                            btn.click()
                                                            break
                                                        except:
                                                            pass
                                            except:
                                                pass
                                                
                                        if popup_detected:
                                            if attempt == 0:
                                                self.update_status("Siebel popup detected. Auto-clicking OK & Retrying...")
                                                continue # Wapas loop ke upar jayega aur dobara pin code dalega
                                            else:
                                                self.update_status("Popup detected again on retry. Pausing for manual entry...")
                                                self.pause_automation()
                                                break
                                        else:
                                            self.update_status("Pin Code accepted successfully.")
                                            break # Koi error nahi aaya, loop se bahar aa jao
                                            
                                    except Exception as e:
                                        self.update_status(f"Warning: Auto-fill Pin Code failed on attempt {attempt+1}: {e}")
                                        if attempt == 1:
                                            self.pause_automation()

                            # Automation Pause condition check
                            while getattr(self, 'is_paused', False):
                                self.sync_browser_controls("⏸️ Fix Address/Pin Code manually, then click Play ▶️")
                                time.sleep(1)
                                # --- FIX: Browser ke Play button se Python ka is_paused bhi check karo ---
                                try:
                                    browser_state = self.driver.execute_script("return window.hiRiseAutomationState ? window.hiRiseAutomationState.action : sessionStorage.getItem('hiRiseState');")
                                    if browser_state == 'running':
                                        self.is_paused = False
                                except:
                                    pass
                                if getattr(self, 'cancel_requested', False):
                                    break
                                    
                            if getattr(self, 'cancel_requested', False):
                                self.update_status("Invoice process cancelled by user. 🛑")
                                break
                                
                            # --- 14. FILL MOBILE NUMBER 2 (AFTER PIN CODE) ---
                            mobile2_val = str(row[mobile2_col]).strip() if mobile2_col else ""
                            if mobile2_val.lower() == 'nan': mobile2_val = ""
                            if mobile2_val.endswith('.0'): mobile2_val = mobile2_val[:-2]

                            if mobile2_val:
                                self.update_status("Auto-filling Mobile Number 2...")
                                try:
                                    mobile2_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_2_1_84_0")))
                                    mobile2_input.click()
                                    time.sleep(0.2)
                                    mobile2_input.clear()
                                    self.driver.execute_script("arguments[0].value = '';", mobile2_input)
                                    mobile2_input.send_keys(Keys.CONTROL, 'a')
                                    mobile2_input.send_keys(Keys.BACKSPACE)
                                    time.sleep(0.2)
                                    mobile2_input.send_keys(mobile2_val)
                                    time.sleep(0.2)
                                except Exception as e:
                                    self.update_status(f"Warning: Auto-fill Mobile Number 2 failed: {e}")

                            # --- 15. VERIFY CUSTOMER DETAILS POPUP ---
                            self.update_status("Waiting for user to verify Customer Details...")
                            self.driver.set_script_timeout(40) # 40 seconds timeout for user response
                            verify_popup_js = """
                            let callback = arguments[arguments.length - 1];
                            let overlay = document.createElement('div');
                            overlay.style.cssText = 'position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,0.6);z-index:9999999;display:flex;align-items:center;justify-content:center;';
                            
                            let box = document.createElement('div');
                            box.style.cssText = 'background:white;padding:25px 30px;border-radius:8px;box-shadow:0 4px 15px rgba(0,0,0,0.3);text-align:center;font-family:Arial;min-width:380px;';
                            
                            let text = document.createElement('p');
                            text.innerHTML = '<b style="font-size:18px;color:#2980b9;">Verify Customer Details</b><br><br>Please verify if the filled Customer Details are correct.<br><br><span style="font-size:13px;color:#7f8c8d;">(Click <b>Yes</b> to continue automatically.<br>Click <b>No</b> to pause and edit manually)</span>';
                            text.style.cssText = 'font-size:15px;color:#333;margin-bottom:25px;line-height:1.5;';
                            
                            let btnYes = document.createElement('button');
                            btnYes.innerText = 'Yes';
                            btnYes.style.cssText = 'background:#27ae60;color:white;border:none;padding:10px 30px;margin-right:15px;border-radius:4px;cursor:pointer;font-size:14px;font-weight:bold;';
                            
                            let btnNo = document.createElement('button');
                            btnNo.innerText = 'No';
                            btnNo.style.cssText = 'background:#e74c3c;color:white;border:none;padding:10px 30px;border-radius:4px;cursor:pointer;font-size:14px;font-weight:bold;';
                            
                            btnYes.onclick = () => { document.body.removeChild(overlay); callback(true); };
                            btnNo.onclick = () => { document.body.removeChild(overlay); callback(false); };
                            
                            box.appendChild(text);
                            box.appendChild(btnYes);
                            box.appendChild(btnNo);
                            overlay.appendChild(box);
                            document.body.appendChild(overlay);
                            """
                            
                            details_correct = self.driver.execute_async_script(verify_popup_js)
                            
                            if not details_correct:
                                self.update_status("User selected 'No'. Pausing automation...")
                                self.pause_automation()
                                while getattr(self, 'is_paused', False):
                                    self.sync_browser_controls("⏸️ Fix Details manually, then click Play ▶️")
                                    time.sleep(1)
                                    # --- FIX: Browser ke Play button se Python ka is_paused bhi check karo ---
                                    try:
                                        browser_state = self.driver.execute_script("return window.hiRiseAutomationState ? window.hiRiseAutomationState.action : sessionStorage.getItem('hiRiseState');")
                                        if browser_state == 'running':
                                            self.is_paused = False
                                    except:
                                        pass
                                    if getattr(self, 'cancel_requested', False):
                                        break
                                        
                            if getattr(self, 'cancel_requested', False):
                                self.update_status("Invoice process cancelled by user. 🛑")
                                break
                                
                            self.update_status("Customer Details Verified. Continuing...")
                            # --- 15.1 SAVE CUSTOMER DETAILS ---
                            self.update_status("Saving updated Customer Details...")
                            try:
                                focus_input = self.driver.find_element(By.NAME, "s_2_1_5_0")
                                focus_input.click()
                                time.sleep(0.2)
                                focus_input.send_keys(Keys.CONTROL, 's')
                            except:
                                try:
                                    ActionChains(self.driver).key_down(Keys.CONTROL).send_keys('s').key_up(Keys.CONTROL).perform()
                                except:
                                    pass
                            time.sleep(2)
                            
                            try:
                                alert = self.driver.switch_to.alert
                                alert.accept()
                                time.sleep(1)
                            except:
                                pass
                                
                            # --- 15.2 NAVIGATE BACK TO ENQUIRY ---
                            if not existing_enq_no and "Enquiry No" in df.columns:
                                existing_enq_no = str(df.at[index, "Enquiry No"]).strip()
                                
                            self.update_status(f"Navigating back to Enquiry {existing_enq_no}...")
                            enq_opened = False
                            
                            # Method 1: Customer Page -> Third Level 'Enquiries' tab
                            try:
                                enq_vctrl_tab = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='Enquiries' and contains(@href, 'vctrl')]")))
                                self.driver.execute_script("arguments[0].click();", enq_vctrl_tab)
                                self.wait_for_portal_load()
                                time.sleep(3)
                                
                                enq_link_elem = self.wait.until(EC.element_to_be_clickable((By.XPATH, f"//td[contains(@id, '_l_Name') or @aria-roledescription='Enquiry #']//a[contains(text(), '{existing_enq_no}')]")))
                                self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", enq_link_elem)
                                time.sleep(0.5)
                                self.driver.execute_script("arguments[0].click();", enq_link_elem)
                                self.wait_for_portal_load()
                                time.sleep(3)
                                enq_opened = True
                            except Exception as e:
                                self.update_status(f"Customer Enquiries tab navigation note: {e}. Trying First Level Enquiries tab...")
                            
                            # Method 2: First Level View Bar 'Enquiries' tab
                            if not enq_opened:
                                try:
                                    enq_main_tab = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(@href, 'sctrl') and contains(., 'Enquiries') and .//img[contains(@src, 'opportunities_icon')]]")))
                                    self.driver.execute_script("arguments[0].click();", enq_main_tab)
                                    self.wait_for_portal_load()
                                    time.sleep(3)
                                    enq_opened = True
                                except Exception as e:
                                    self.update_status(f"Warning: Could not open Enquiries tab: {e}")
                                    
                            # --- 15.3 PROCEED TO QUOTES & BOOKING ---
                            self.process_enquiry_to_booking(df, index, row, file_path, target_mtoc, target_desc, target_variant, frame_no, cursor)
                            continue

                        except Exception as e:
                            self.update_status(f"Warning: Could not click First Name link: {e}")

                    if not found_enquiry:
                        self.update_status(f"No Enquiry found for Mobile {mobile_no}. Navigating to Customer Tab...")
                        try:
                            # First Level View Bar me Customer Tab par click karna
                            customer_tab = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(., 'Customer') and contains(@href, 'sctrl')]")))
                            self.driver.execute_script("arguments[0].click();", customer_tab)
                            time.sleep(3)
                            
                            # Second Level View Bar me Customer Home par click karna
                            self.update_status("Navigating to Customer Home...")
                            cust_home_tab = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(., 'Customer Home')]")))
                            self.driver.execute_script("arguments[0].click();", cust_home_tab)
                            time.sleep(2)

                            # Add Customer me First Name enter karna
                            customer_name_excel = str(row[customer_col]).strip() if customer_col else ""
                            if customer_name_excel:
                                self.update_status(f"Entering Customer Name: {customer_name_excel}...")
                                first_name_input = self.wait.until(EC.element_to_be_clickable((By.NAME, "s_2_1_19_0")))
                                first_name_input.click()
                                time.sleep(0.2)
                                first_name_input.clear()
                                self.driver.execute_script("arguments[0].value = '';", first_name_input)
                                first_name_input.send_keys(Keys.CONTROL, 'a')
                                first_name_input.send_keys(Keys.BACKSPACE)
                                time.sleep(0.2)
                                first_name_input.send_keys(customer_name_excel)
                                time.sleep(1)
                                
                                # Check and clear Middle Name
                                self.update_status("Checking and clearing Middle Name...")
                                middle_name_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_2_1_2_0")))
                                middle_name_input.click()
                                time.sleep(0.2)
                                middle_name_input.clear()
                                self.driver.execute_script("arguments[0].value = '';", middle_name_input)
                                middle_name_input.send_keys(Keys.CONTROL, 'a')
                                middle_name_input.send_keys(Keys.BACKSPACE)
                                time.sleep(0.2)

                                # Check and clear Last Name
                                self.update_status("Checking and clearing Last Name...")
                                last_name_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_2_1_18_0")))
                                last_name_input.click()
                                time.sleep(0.2)
                                last_name_input.clear()
                                self.driver.execute_script("arguments[0].value = '';", last_name_input)
                                last_name_input.send_keys(Keys.CONTROL, 'a')
                                last_name_input.send_keys(Keys.BACKSPACE)
                                time.sleep(0.2)
                                
                                # Enter Mobile Phone #
                                if mobile_no:
                                    self.update_status(f"Entering Mobile Phone #: {mobile_no}...")
                                    mobile_phone_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_2_1_0_0")))
                                    mobile_phone_input.click()
                                    time.sleep(0.2)
                                    mobile_phone_input.clear()
                                    self.driver.execute_script("arguments[0].value = '';", mobile_phone_input)
                                    mobile_phone_input.send_keys(Keys.CONTROL, 'a')
                                    mobile_phone_input.send_keys(Keys.BACKSPACE)
                                    time.sleep(0.2)
                                    mobile_phone_input.send_keys(mobile_no)
                                    time.sleep(0.2)
                                    
                                # Consent For Calling
                                self.update_status("Selecting Consent For Calling: Yes...")
                                self.set_siebel_dropdown("s_2_1_1_0", "Yes")
                                time.sleep(0.5)
                                
                                # Gender
                                self.update_status("Selecting Gender: M...")
                                self.set_siebel_dropdown("s_2_1_3_0", "M")
                                time.sleep(0.5)
                                
                                # Add & Go
                                self.update_status("Clicking 'Add & Go' button...")
                                self.click_siebel_button("Add Form:Add & Go")
                                time.sleep(3)
                                
                                # Navigating to Customer List Tab
                                self.update_status("Navigating to Customer List...")
                                cust_list_tab = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(text(), 'Customer List')]")))
                                self.driver.execute_script("arguments[0].click();", cust_list_tab)
                                time.sleep(3)
                                
                                self.update_status("Setting visibility to 'My Customers'...")
                                vis_drop = self.wait.until(EC.presence_of_element_located((By.NAME, "s_vis_div")))
                                from selenium.webdriver.support.ui import Select
                                select_obj = Select(vis_drop)
                                if select_obj.first_selected_option.text != "My Customers":
                                    select_obj.select_by_visible_text("My Customers")
                                    time.sleep(2)
                                    
                                # --- 12. FILL ADDRESS 1, ADDRESS 2 AND LOCATION ---
                                addr1_val = str(row[addr1_col]).strip() if addr1_col else ""
                                if addr1_val.lower() == 'nan': addr1_val = ""
                                
                                addr2_val = str(row[addr2_col]).strip() if addr2_col else ""
                                if addr2_val.lower() == 'nan': addr2_val = ""
                                
                                loc_val = str(row[loc_col]).strip() if loc_col else ""
                                if loc_val.lower() == 'nan': loc_val = ""
                                
                                pin_val = str(row[pin_col]).strip() if pin_col else ""
                                if pin_val.lower() == 'nan': pin_val = ""
                                if pin_val.endswith('.0'): pin_val = pin_val[:-2]

                                if addr1_val:
                                    self.update_status("Auto-filling Address 1...")
                                    try:
                                        addr1_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_3_1_5_0")))
                                        addr1_input.click()
                                        time.sleep(0.2)
                                        addr1_input.clear()
                                        self.driver.execute_script("arguments[0].value = '';", addr1_input)
                                        addr1_input.send_keys(Keys.CONTROL, 'a')
                                        addr1_input.send_keys(Keys.BACKSPACE)
                                        time.sleep(0.2)
                                        addr1_input.send_keys(addr1_val)
                                        time.sleep(0.2)
                                    except Exception as e:
                                        self.update_status(f"Warning: Auto-fill Address 1 failed: {e}")

                                combined_addr2 = addr2_val
                                if loc_val:
                                    combined_addr2 = f"{addr2_val} {loc_val}".strip()
                                
                                if combined_addr2:
                                    self.update_status("Auto-filling Address 2 & Location...")
                                    try:
                                        addr2_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_3_1_6_0")))
                                        addr2_input.click()
                                        time.sleep(0.2)
                                        addr2_input.clear()
                                        self.driver.execute_script("arguments[0].value = '';", addr2_input)
                                        addr2_input.send_keys(Keys.CONTROL, 'a')
                                        addr2_input.send_keys(Keys.BACKSPACE)
                                        time.sleep(0.2)
                                        addr2_input.send_keys(combined_addr2)
                                        time.sleep(0.2)
                                    except Exception as e:
                                        self.update_status(f"Warning: Auto-fill Address 2 failed: {e}")

                                # --- 12.5 FILL STATE (DEFAULT GUJARAT) ---
                                self.update_status("Verifying and selecting State (Gujarat)...")
                                try:
                                    self.set_siebel_dropdown("s_3_1_67_0", "Gujarat")
                                except Exception as e:
                                    self.update_status(f"Warning: Auto-fill State failed: {e}")

                                # --- 13. PIN CODE VERIFICATION & AUTO-FILL ---
                                self.update_status("Verifying Pin Code...")
                                if len(pin_val) != 6 or not pin_val.isdigit():
                                    self.update_status("Invalid Pin Code format. Showing error popup...")
                                    if pin_col: highlight_cell(pin_col)
                                    self.driver.execute_script("alert('Invalid Pin Code. Please enter the correct Pin Code manually.');")
                                    
                                    try:
                                        WebDriverWait(self.driver, 300).until(EC.alert_is_present())
                                        while True:
                                            try:
                                                self.driver.switch_to.alert.text
                                                time.sleep(1)
                                            except:
                                                break
                                    except:
                                        pass
                                        
                                    self.pause_automation()
                                else:
                                    self.update_status("Auto-filling 6-digit Pin Code...")
                                    for attempt in range(2):
                                        try:
                                            pin_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_3_1_66_0")))
                                            
                                            # Agar pehle se koi Pin Code bhara hua ho, usko detect karke completely remove karna
                                            existing_pin = pin_input.get_attribute("value") or ""
                                            existing_pin = existing_pin.strip()
                                            if existing_pin:
                                                self.update_status(f"Existing Pin Code '{existing_pin}' found. Removing and replacing with Excel Pin Code: {pin_val}...")
                                            else:
                                                self.update_status(f"Entering Excel Pin Code: {pin_val}...")
                                            
                                            # 1. Click to focus
                                            pin_input.click()
                                            time.sleep(0.2)
                                            
                                            # 2. Complete clear (Selenium clear + JavaScript DOM wipe + Keystrokes)
                                            try:
                                                pin_input.clear()
                                            except:
                                                pass
                                            
                                            self.driver.execute_script("""
                                                var el = arguments[0];
                                                el.value = '';
                                                el.dispatchEvent(new Event('input', { bubbles: true }));
                                                el.dispatchEvent(new Event('change', { bubbles: true }));
                                            """, pin_input)
                                            time.sleep(0.1)
                                            
                                            pin_input.send_keys(Keys.CONTROL, 'a')
                                            pin_input.send_keys(Keys.BACKSPACE)
                                            pin_input.send_keys(Keys.END)
                                            for _ in range(12):
                                                pin_input.send_keys(Keys.BACKSPACE)
                                            pin_input.send_keys(Keys.HOME)
                                            for _ in range(12):
                                                pin_input.send_keys(Keys.DELETE)
                                            time.sleep(0.1)
                                            
                                            # 3. Enter Excel Pin Code
                                            pin_input.send_keys(pin_val)
                                            time.sleep(0.2)
                                            
                                            pin_input.send_keys(Keys.TAB)
                                            time.sleep(2)
                                            
                                            popup_detected = False
                                            alert_text = ""
                                            
                                            try:
                                                WebDriverWait(self.driver, 1.5).until(EC.alert_is_present())
                                                alert = self.driver.switch_to.alert
                                                alert_text = alert.text
                                                alert.accept()
                                                popup_detected = True
                                                time.sleep(1)
                                            except:
                                                pass
                                                
                                            if not popup_detected:
                                                try:
                                                    dialogs = self.driver.find_elements(By.XPATH, "//div[contains(@class, 'ui-dialog') and contains(@style, 'display: block')]")
                                                    if dialogs:
                                                        popup_detected = True
                                                        for btn in self.driver.find_elements(By.XPATH, "//div[contains(@class, 'ui-dialog') and contains(@style, 'display: block')]//button[contains(., 'OK') or contains(., 'Close')]"):
                                                            try:
                                                                btn.click()
                                                                break
                                                            except:
                                                                pass
                                                except:
                                                    pass
                                                    
                                            if popup_detected:
                                                if attempt == 0:
                                                    self.update_status("Siebel popup detected. Auto-clicking OK & Retrying...")
                                                    continue
                                                else:
                                                    self.update_status("Popup detected again on retry. Pausing for manual entry...")
                                                    self.pause_automation()
                                                    break
                                            else:
                                                self.update_status("Pin Code accepted successfully.")
                                                break
                                                
                                        except Exception as e:
                                            self.update_status(f"Warning: Auto-fill Pin Code failed on attempt {attempt+1}: {e}")
                                            if attempt == 1:
                                                self.pause_automation()

                                while getattr(self, 'is_paused', False):
                                    self.sync_browser_controls("⏸️ Fix Address/Pin Code manually, then click Play ▶️")
                                    time.sleep(1)
                                    # --- FIX: Browser ke Play button se Python ka is_paused bhi check karo ---
                                    try:
                                        browser_state = self.driver.execute_script("return window.hiRiseAutomationState ? window.hiRiseAutomationState.action : sessionStorage.getItem('hiRiseState');")
                                        if browser_state == 'running':
                                            self.is_paused = False
                                    except:
                                        pass
                                    if getattr(self, 'cancel_requested', False):
                                        break
                                        
                                if getattr(self, 'cancel_requested', False):
                                    self.update_status("Invoice process cancelled by user. 🛑")
                                    break
                                    
                                # --- 15. VERIFY CUSTOMER DETAILS POPUP ---
                                self.update_status("Waiting for user to verify Customer Details...")
                                self.driver.set_script_timeout(40)
                                verify_popup_js = """
                                let callback = arguments[arguments.length - 1];
                                let overlay = document.createElement('div');
                                overlay.style.cssText = 'position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,0.6);z-index:9999999;display:flex;align-items:center;justify-content:center;';
                                
                                let box = document.createElement('div');
                                box.style.cssText = 'background:white;padding:25px 30px;border-radius:8px;box-shadow:0 4px 15px rgba(0,0,0,0.3);text-align:center;font-family:Arial;min-width:380px;';
                                
                                let text = document.createElement('p');
                                text.innerHTML = '<b style="font-size:18px;color:#2980b9;">Verify Customer Details</b><br><br>Please verify if the filled Customer Details are correct.<br><br><span style="font-size:13px;color:#7f8c8d;">(Click <b>Yes</b> to continue automatically.<br>Click <b>No</b> to pause and edit manually)</span>';
                                text.style.cssText = 'font-size:15px;color:#333;margin-bottom:25px;line-height:1.5;';
                                
                                let btnYes = document.createElement('button');
                                btnYes.innerText = 'Yes';
                                btnYes.style.cssText = 'background:#27ae60;color:white;border:none;padding:10px 30px;margin-right:15px;border-radius:4px;cursor:pointer;font-size:14px;font-weight:bold;';
                                
                                let btnNo = document.createElement('button');
                                btnNo.innerText = 'No';
                                btnNo.style.cssText = 'background:#e74c3c;color:white;border:none;padding:10px 30px;border-radius:4px;cursor:pointer;font-size:14px;font-weight:bold;';
                                
                                btnYes.onclick = () => { document.body.removeChild(overlay); callback(true); };
                                btnNo.onclick = () => { document.body.removeChild(overlay); callback(false); };
                                
                                box.appendChild(text);
                                box.appendChild(btnYes);
                                box.appendChild(btnNo);
                                overlay.appendChild(box);
                                document.body.appendChild(overlay);
                                """
                                
                                details_correct = self.driver.execute_async_script(verify_popup_js)
                                
                                if not details_correct:
                                    self.update_status("User selected 'No'. Pausing automation...")
                                    self.pause_automation()
                                    while getattr(self, 'is_paused', False):
                                        self.sync_browser_controls("⏸️ Fix Details manually, then click Play ▶️")
                                        time.sleep(1)
                                        # --- FIX: Browser ke Play button se Python ka is_paused bhi check karo ---
                                        try:
                                            browser_state = self.driver.execute_script("return window.hiRiseAutomationState ? window.hiRiseAutomationState.action : sessionStorage.getItem('hiRiseState');")
                                            if browser_state == 'running':
                                                self.is_paused = False
                                        except:
                                            pass
                                        if getattr(self, 'cancel_requested', False):
                                            break
                                            
                                if getattr(self, 'cancel_requested', False):
                                    self.update_status("Invoice process cancelled by user. 🛑")
                                    break
                                    
                                self.update_status("Customer Details Verified. Continuing...")
                                
                                # --- 15.5 CHECK FOR ADDRESS DUPLICATE ERROR ---
                                self.update_status("Saving and checking for address uniqueness...")
                                for attempt in range(4):
                                    try:
                                        # Regain focus before saving
                                        focus_input = self.driver.find_element(By.NAME, "s_3_1_5_0")
                                        focus_input.click()
                                        time.sleep(0.2)
                                        focus_input.send_keys(Keys.CONTROL, 's')
                                    except:
                                        try:
                                            ActionChains(self.driver).key_down(Keys.CONTROL).send_keys('s').key_up(Keys.CONTROL).perform()
                                        except: pass
                                    time.sleep(1.5)
                                    try:
                                        alert = self.driver.switch_to.alert
                                        alert_text = alert.text
                                        if "SBL-DAT-00382" in alert_text or "Address Name" in alert_text:
                                            alert.accept()
                                            self.update_status(f"Duplicate address found. Appending '.' (Attempt {attempt+1})...")
                                            try:
                                                # Try modifying Address 2 first
                                                addr2_input = self.driver.find_element(By.NAME, "s_3_1_6_0")
                                                addr2_input.click()
                                                time.sleep(0.2)
                                                addr2_input.send_keys(Keys.END)
                                                addr2_input.send_keys(".")
                                                addr2_input.send_keys(Keys.TAB)
                                            except:
                                                try:
                                                    # Fallback to Address 1
                                                    addr1_input = self.driver.find_element(By.NAME, "s_3_1_5_0")
                                                    addr1_input.click()
                                                    time.sleep(0.2)
                                                    addr1_input.send_keys(Keys.END)
                                                    addr1_input.send_keys(".")
                                                    addr1_input.send_keys(Keys.TAB)
                                                except:
                                                    pass
                                            time.sleep(1)
                                            continue
                                        else:
                                            alert.accept()
                                            break
                                    except:
                                        break # No alert, saved successfully

                                # --- 16. CLICK FIRST NAME LINK TO OPEN CUSTOMER ---
                                self.update_status("Verifying 'First Name' column in Customer List...")
                                try:
                                    # Verify First Name Title Header
                                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[contains(@id, 'jqgh_s_') and contains(@id, '_l_First_Name') and contains(., 'First Name')]")))
                                    
                                    # Find First Name Hyperlink in the grid
                                    first_name_link = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//td[contains(@id, '_l_First_Name') and @aria-roledescription='First Name']//a")))
                                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", first_name_link)
                                    time.sleep(0.5)
                                    
                                    # Click the hyperlink
                                    self.update_status("Clicking Customer First Name hyperlink...")
                                    self.driver.execute_script("arguments[0].click();", first_name_link)
                                    self.wait_for_portal_load()
                                    time.sleep(3) # Wait for customer details page to load
                                    
                                    # --- 17. NAVIGATE TO ENQUIRIES TAB (THIRD LEVEL VIEW BAR) ---
                                    self.update_status("Navigating to Enquiries Tab (Third Level)...")
                                    enq_vctrl_tab = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='Enquiries' and contains(@href, 'vctrl')]")))
                                    self.driver.execute_script("arguments[0].click();", enq_vctrl_tab)
                                    time.sleep(3)
                                    
                                    # --- 18. CLICK 'NEW' BUTTON TO CREATE ENQUIRY ---
                                    self.update_status("Clicking 'New' button to create new Enquiry...")
                                    self.click_siebel_button("Enquiries List:New")
                                    self.wait_for_portal_load()
                                    time.sleep(3) # Wait for the new enquiry row to be generated
                                    
                                    # --- 19. FILL ENQUIRY DETAILS (RANDOM FROM STATIC MASTER) ---
                                    self.update_status("Filling Enquiry Type, Customer Type & Enquiry Source randomly...")
                                    
                                    enq_types = ["Walk-In", "Telephonic", "Digital", "Outdoor Activity"]
                                    cust_types = ["First Time Buyer", "Additional Buyer", "Replacement Buyer"]
                                    enq_sources = ["Banner", "Banner / Leaflet", "Call at Showroom", "Canopy", "Cold Calling", "Corporate Activity", "Demo Van", "Digital Campaign", "Display Activity", "Door 2 Door Activity", "EV Concept Store", "Exchange", "FM Campaign", "Facebook", "Friend", "Hoarding", "Inst. Activity", "Leaflet", "Mall Activity", "Mall Activity / Mela", "Mela", "My Honda App", "Newspaper", "Online Booking", "Online Finance", "Outdoor Activity", "Radio", "Relative", "Roadshow", "Safety Activity", "Showroom", "Showroom Walkin", "TV", "Tag", "Tagging", "Wall Wrap", "Website", "Workshop"]
                                    
                                    # Ensure it picks a DIFFERENT option than the last time
                                    avail_enq_types = [x for x in enq_types if x != last_enq_type] if len(enq_types) > 1 else enq_types
                                    avail_cust_types = [x for x in cust_types if x != last_cust_type] if len(cust_types) > 1 else cust_types
                                    avail_enq_sources = [x for x in enq_sources if x != last_enq_source] if len(enq_sources) > 1 else enq_sources
                                    
                                    rand_enq_type = random.choice(avail_enq_types)
                                    rand_cust_type = random.choice(avail_cust_types)
                                    rand_enq_source = random.choice(avail_enq_sources)
                                    
                                    last_enq_type = rand_enq_type
                                    last_cust_type = rand_cust_type
                                    last_enq_source = rand_enq_source
                                    
                                    try:
                                        self.update_status(f"Setting Enquiry Type (from Static Master) to: {rand_enq_type}")
                                        self.set_siebel_dropdown("s_1_2_66_0", rand_enq_type, "s_1_2_66_0_icon")
                                        time.sleep(0.5)
                                        
                                        self.update_status(f"Setting Customer Type (from Static Master) to: {rand_cust_type}")
                                        self.set_siebel_dropdown("s_1_2_53_0", rand_cust_type, "s_1_2_53_0_icon")
                                        time.sleep(0.5)
                                        
                                        self.update_status(f"Setting Enquiry Source (from Static Master) to: {rand_enq_source}")
                                        self.set_siebel_dropdown("s_1_2_56_0", rand_enq_source, "s_1_2_56_0_icon")
                                        time.sleep(0.5)
                                        
                                        self.update_status("Setting Customer Category (from Static Master) to: Individual")
                                        self.set_siebel_dropdown("s_1_2_52_0", "Individual", "s_1_2_52_0_icon")
                                        time.sleep(0.5)
                                        
                                        self.update_status("Setting Enquiry Category (from Static Master) to: Individual")
                                        self.set_siebel_dropdown("s_1_2_54_0", "Individual", "s_1_2_54_0_icon")
                                        time.sleep(0.5)
                                        
                                        # --- SET PURCHASE TYPE (CASH / FINANCE) FOR NEW ENQUIRY ---
                                        finance_val_new = str(row[finance_col]).strip() if finance_col else ""
                                        if finance_val_new.lower() in ['nan', 'nat', 'none', 'null']:
                                            finance_val_new = ""
                                        purchase_type_new = "Finance" if finance_val_new else "Cash"
                                        
                                        self.update_status(f"Setting Purchase Type to: {purchase_type_new}")
                                        self.set_siebel_dropdown("s_1_2_61_0", purchase_type_new, "s_1_2_61_0_icon")
                                        time.sleep(0.5)
                                        
                                        # --- SET ASSIGNED TO (DSE) ---
                                        exec_name_excel = str(row[exec_col]).strip() if exec_col else ""
                                        if exec_name_excel and exec_name_excel.lower() not in ['nan', 'nat', 'none', 'null']:
                                            self.update_status(f"Verifying Executive Name: {exec_name_excel}...")
                                            cursor.execute("SELECT EmployeeID FROM Employees WHERE EmployeeName = %s", (exec_name_excel,))
                                            e_row = cursor.fetchone()
                                            
                                            if e_row and e_row[0]:
                                                exec_id = str(e_row[0]).strip()
                                                self.update_status(f"Executive matched! Setting Assigned To (DSE) to Employee ID: {exec_id}...")
                                                
                                                try:
                                                    dse_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_1_2_34_0")))
                                                    dse_input.click()
                                                    time.sleep(0.2)
                                                    dse_input.send_keys(Keys.CONTROL, 'a')
                                                    dse_input.send_keys(Keys.BACKSPACE)
                                                    dse_input.send_keys(exec_id)
                                                    dse_input.send_keys(Keys.TAB)
                                                    time.sleep(1)
                                                    
                                                    # Verify if accepted
                                                    check_val = dse_input.get_attribute("value")
                                                    if not check_val: check_val = dse_input.get_attribute("title")
                                                    if not check_val: check_val = self.driver.execute_script("return arguments[0].value;", dse_input)
                                                    if not check_val: check_val = ""
                                                    
                                                    if exec_id.upper() not in str(check_val).upper() and exec_name_excel.upper() not in str(check_val).upper():
                                                        self.update_status("Direct fill failed. Opening Assigned To (DSE) pick applet...")
                                                        dse_icon = self.wait.until(EC.element_to_be_clickable((By.ID, "s_1_2_34_0_icon")))
                                                        self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", dse_icon)
                                                        time.sleep(0.5)
                                                        self.driver.execute_script("arguments[0].click();", dse_icon)
                                                        time.sleep(2)
                                                        
                                                        # Verify User ID Title
                                                        self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[contains(@id, 'jqgh_s_') and contains(@id, '_l_Login_Name') and contains(., 'User ID')]")))
                                                        time.sleep(1)
                                                        
                                                        # Search and select User ID in popup
                                                        user_id_xpath = f"//td[@title='{exec_id}' and contains(@id, '_s_')]"
                                                        user_found = False
                                                        
                                                        try:
                                                            user_cell = self.driver.find_element(By.XPATH, user_id_xpath)
                                                            self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", user_cell)
                                                            time.sleep(0.2)
                                                            self.driver.execute_script("arguments[0].click();", user_cell)
                                                            time.sleep(0.5)
                                                            user_found = True
                                                        except:
                                                            for _ in range(5):
                                                                try:
                                                                    next_btn = self.driver.find_element(By.XPATH, "//span[contains(@class, 'ui-icon-seek-next')]")
                                                                    if "ui-state-disabled" in next_btn.get_attribute("class"):
                                                                        break
                                                                    self.driver.execute_script("arguments[0].click();", next_btn)
                                                                    time.sleep(1)
                                                                    user_cell = self.driver.find_element(By.XPATH, user_id_xpath)
                                                                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", user_cell)
                                                                    time.sleep(0.2)
                                                                    self.driver.execute_script("arguments[0].click();", user_cell)
                                                                    time.sleep(0.5)
                                                                    user_found = True
                                                                    break
                                                                except:
                                                                    pass
                                                                    
                                                        if user_found:
                                                            ok_btn = self.driver.find_element(By.XPATH, "//button[contains(@title, 'OK') or @title='Pick Employee List:OK']")
                                                            self.driver.execute_script("arguments[0].click();", ok_btn)
                                                            time.sleep(2)
                                                        else:
                                                            self.update_status(f"Warning: User ID '{exec_id}' not found in pick applet.")
                                                            try:
                                                                cancel_btn = self.driver.find_element(By.XPATH, "//button[contains(@title, 'Cancel')]")
                                                                self.driver.execute_script("arguments[0].click();", cancel_btn)
                                                                time.sleep(1)
                                                            except: pass
                                                            
                                                            self.driver.execute_script("alert('Executive name could not be verified. Please select manually.');")
                                                            try:
                                                                WebDriverWait(self.driver, 300).until(EC.alert_is_present())
                                                                while True:
                                                                    try:
                                                                        self.driver.switch_to.alert.text
                                                                        time.sleep(1)
                                                                    except: break
                                                            except: pass
                                                            self.pause_automation()
                                                except Exception as e:
                                                    self.update_status(f"Warning: Could not set Assigned To (DSE): {e}")
                                            else:
                                                self.update_status(f"Error: Executive Name '{exec_name_excel}' not found in database.")
                                            
                                                if exec_col: highlight_cell(exec_col)
                                                
                                                self.driver.execute_script("alert('Executive name could not be verified. Please select manually.');")
                                                try:
                                                    WebDriverWait(self.driver, 300).until(EC.alert_is_present())
                                                    while True:
                                                        try:
                                                            self.driver.switch_to.alert.text
                                                            time.sleep(1)
                                                        except: break
                                                except: pass
                                                self.pause_automation()
                                                
                                            while getattr(self, 'is_paused', False):
                                                self.sync_browser_controls("⏸️ Select Assigned To (DSE) manually, then click Play ▶️")
                                                time.sleep(1)
                                                # --- FIX: Browser Play button se resume karo ---
                                                try:
                                                    browser_state = self.driver.execute_script("return window.hiRiseAutomationState ? window.hiRiseAutomationState.action : sessionStorage.getItem('hiRiseState');")
                                                    if browser_state == 'running':
                                                        self.is_paused = False
                                                except:
                                                    pass
                                                if getattr(self, 'cancel_requested', False):
                                                    break
                                        
                                        # --- SET FINANCIER (IF FINANCE) ---
                                        if purchase_type_new.upper() == "FINANCE" and finance_val_new:
                                            self.update_status(f"Verifying Financier Name: {finance_val_new}...")
                                            cursor.execute("SELECT FinanceName FROM Finance WHERE FinanceName = %s", (finance_val_new,))
                                            f_row = cursor.fetchone()
                                            
                                            target_finance_name = "Others"
                                            if f_row and f_row[0]:
                                                target_finance_name = str(f_row[0]).strip()
                                                self.update_status(f"Financier matched! Setting Financier to: {target_finance_name}...")
                                            else:
                                                self.update_status(f"Financier '{finance_val_new}' not found in DB. Setting to: Others...")
                                                
                                            try:
                                                fin_input = self.wait.until(EC.presence_of_element_located((By.NAME, "s_1_2_37_0")))
                                                fin_input.click()
                                                time.sleep(0.2)
                                                fin_input.send_keys(Keys.CONTROL, 'a')
                                                fin_input.send_keys(Keys.BACKSPACE)
                                                fin_input.send_keys(target_finance_name)
                                                fin_input.send_keys(Keys.TAB)
                                                time.sleep(1)
                                                
                                                # Verify if accepted
                                                check_val = fin_input.get_attribute("value")
                                                if not check_val: check_val = fin_input.get_attribute("title")
                                                if not check_val: check_val = self.driver.execute_script("return arguments[0].value;", fin_input)
                                                if not check_val: check_val = ""
                                                
                                                if target_finance_name.upper() not in str(check_val).upper():
                                                    self.update_status(f"Direct fill failed. Opening Pick Financier applet for '{target_finance_name}'...")
                                                    fin_icon = self.wait.until(EC.element_to_be_clickable((By.ID, "s_1_2_37_0_icon")))
                                                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", fin_icon)
                                                    time.sleep(0.5)
                                                    self.driver.execute_script("arguments[0].click();", fin_icon)
                                                    time.sleep(2)
                                                    
                                                    # Verify Name Title
                                                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[contains(@id, 'jqgh_s_') and contains(@id, '_l_Name') and contains(., 'Name')]")))
                                                    time.sleep(1)
                                                    
                                                    finance_found = False
                                                    for _ in range(15):
                                                        try:
                                                            fin_cell = self.driver.find_element(By.XPATH, f"//td[@aria-roledescription='Name' and @title='{target_finance_name}']")
                                                            self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", fin_cell)
                                                            time.sleep(0.2)
                                                            self.driver.execute_script("arguments[0].click();", fin_cell)
                                                            time.sleep(0.5)
                                                            
                                                            try:
                                                                ok_btn = self.driver.find_element(By.XPATH, "//button[contains(@title, 'OK') or @title='Pick Financier:OK']")
                                                                self.driver.execute_script("arguments[0].click();", ok_btn)
                                                                time.sleep(1)
                                                            except: pass
                                                            finance_found = True
                                                            break
                                                        except:
                                                            try:
                                                                next_btn = self.driver.find_element(By.XPATH, "//span[contains(@class, 'ui-icon-seek-next')]")
                                                                if "ui-state-disabled" in next_btn.get_attribute("class"):
                                                                    break
                                                                self.driver.execute_script("arguments[0].click();", next_btn)
                                                                time.sleep(1)
                                                            except: break
                                                            
                                                    if not finance_found:
                                                        self.update_status(f"Warning: Financier '{target_finance_name}' not found in pick applet.")
                                                        try:
                                                            cancel_btn = self.driver.find_element(By.XPATH, "//button[contains(@title, 'Cancel')]")
                                                            self.driver.execute_script("arguments[0].click();", cancel_btn)
                                                            time.sleep(1)
                                                        except: pass
                                                        self.driver.execute_script(f"alert('Financier \\'{target_finance_name}\\' could not be verified in portal. Please select manually.');")
                                                        try:
                                                            WebDriverWait(self.driver, 300).until(EC.alert_is_present())
                                                            while True:
                                                                try:
                                                                    self.driver.switch_to.alert.text
                                                                    time.sleep(1)
                                                                except: break
                                                        except: pass
                                                        self.pause_automation()
                                            except Exception as e:
                                                self.update_status(f"Warning: Could not set Financier: {e}")
                                                
                                            while getattr(self, 'is_paused', False):
                                                self.sync_browser_controls("⏸️ Select Financier manually, then click Play ▶️")
                                                time.sleep(1)
                                                # --- FIX: Browser Play button se resume karo ---
                                                try:
                                                    browser_state = self.driver.execute_script("return window.hiRiseAutomationState ? window.hiRiseAutomationState.action : sessionStorage.getItem('hiRiseState');")
                                                    if browser_state == 'running':
                                                        self.is_paused = False
                                                except:
                                                    pass
                                                if getattr(self, 'cancel_requested', False):
                                                    break
                                        
                                        # --- SET MODEL CATEGORY AND MODEL NAME ---
                                        if target_category:
                                            self.update_status(f"Setting Model Category to: {target_category}")
                                            self.set_siebel_dropdown("s_1_2_42_0", target_category, "s_1_2_42_0_icon")
                                            time.sleep(0.5)
                                            
                                        if target_model:
                                            self.update_status(f"Setting Model Name to: {target_model}")
                                            self.set_siebel_dropdown("s_1_2_43_0", target_model, "s_1_2_43_0_icon")
                                            time.sleep(0.5)
                                            
                                        if target_variant:
                                            self.update_status(f"Setting Model Variant to: {target_variant}")
                                            self.set_siebel_dropdown("s_1_2_44_0", target_variant, "s_1_2_44_0_icon")
                                            time.sleep(0.5)
                                            
                                        # --- SET COUNTER/NON-COUNTER SALE (ONLY IF FINANCE) ---
                                        if purchase_type_new.upper() == "FINANCE":
                                            self.update_status("Setting Counter/Non-Counter to: Counter Sale")
                                            self.set_siebel_dropdown("s_1_2_51_0", "Counter Sale", "s_1_2_51_0_icon")
                                            time.sleep(0.5)

                                        # Save the new enquiry details
                                        self.update_status("Saving new Enquiry details...")
                                        try:
                                            # Focus regain karne ke liye pehle kisi field par click karein
                                            safe_input = self.driver.find_element(By.NAME, "s_1_2_54_0") # Enquiry Category
                                            self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", safe_input)
                                            time.sleep(0.5)
                                            safe_input.click()
                                            time.sleep(0.5)
                                            safe_input.send_keys(Keys.CONTROL, 's')
                                        except Exception as e:
                                            self.update_status(f"Warning during save focus: {e}")
                                            try:
                                                self.driver.find_element(By.TAG_NAME, 'body').send_keys(Keys.CONTROL, 's')
                                            except:
                                                ActionChains(self.driver).key_down(Keys.CONTROL).send_keys('s').key_up(Keys.CONTROL).perform()
                                        time.sleep(3)
                                        
                                        # --- VERIFY ENQUIRIES TAB & READ ENQUIRY NUMBER ---
                                        self.update_status("Verifying Enquiries tab & reading generated Enquiry Number...")
                                        try:
                                            # Verify Third Level View Bar Enquiries Tab is still active
                                            self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='Enquiries' and contains(@href, 'vctrl')]")))
                                            
                                            # Read Enquiry # Header
                                            self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[contains(@id, 'jqgh_s_') and contains(@id, '_l_Name') and contains(., 'Enquiry #')]")))
                                            
                                            # Read generated Enquiry Number
                                            enq_no_elem = self.wait.until(EC.presence_of_element_located((By.XPATH, "//td[@aria-roledescription='Enquiry #']//a")))
                                            new_enquiry_no = enq_no_elem.text.strip()
                                            
                                            # Read Stage 1 (Enquiry) Date
                                            self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[contains(@id, 'jqgh_s_') and contains(@id, '_l_Stage_1_Date') and contains(., 'Stage 1 (Enquiry)')]")))
                                            stage1_elem = self.wait.until(EC.presence_of_element_located((By.XPATH, "//td[contains(@id, '_l_Stage_1_Date') and @aria-roledescription='Stage 1 (Enquiry)']")))
                                            new_stage1_date = stage1_elem.get_attribute("title")
                                            if not new_stage1_date:
                                                new_stage1_date = stage1_elem.text.strip()
                                            
                                            if new_enquiry_no:
                                                self.update_status(f"Successfully generated new Enquiry Number: {new_enquiry_no} | Date: {new_stage1_date}")
                                                # --- SAVE TO EXCEL ---
                                                df.at[index, "Enquiry No"] = new_enquiry_no
                                                df.at[index, "Stage 1 (Enquiry)"] = new_stage1_date
                                                if file_path:
                                                    try:
                                                        df.to_excel(file_path, index=False)
                                                        self.update_status("Enquiry No & Date saved to Excel.")
                                                    except Exception as ex:
                                                        self.update_status(f"Warning: Could not save to Excel (file might be open): {ex}")
                                                
                                                # --- CLICK NEW ENQUIRY HYPERLINK & VERIFY TABS ---
                                                self.update_status(f"Clicking on new Enquiry Number hyperlink: {new_enquiry_no}...")
                                                self.driver.execute_script("arguments[0].click();", enq_no_elem)
                                                self.wait_for_portal_load()
                                                time.sleep(3) # Wait for page load
                                                
                                                self.update_status("Verifying navigation to First Level Enquiries, Second Level Enquiries List & Third Level MTOC#...")
                                                try:
                                                    # Verify First Level View Bar 'Enquiries' (with icon) and Second Level 'Enquiries List'
                                                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(@href, 'sctrl') and contains(., 'Enquiries') and .//img[contains(@src, 'opportunities_icon')]]")))
                                                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and contains(@href, 'sctrl') and contains(., 'Enquiries List')]")))
                                                    
                                                    # Verify Third Level View Bar 'MTOC#'
                                                    self.wait.until(EC.presence_of_element_located((By.XPATH, "//a[contains(@class, 'ui-tabs-anchor') and text()='MTOC#' and contains(@href, 'vctrl')]")))
                                                    
                                                    self.update_status("Navigation Verified: Successfully reached Enquiries List & MTOC# view.")
                                                    
                                                    self.process_enquiry_to_booking(df, index, row, file_path, target_mtoc, target_desc, target_variant, frame_no, cursor)
                                                except Exception as e:
                                                    self.update_status(f"Warning: Could not verify tabs: {e}")
                                            else:
                                                self.update_status("Warning: Enquiry Number is blank.")
                                        except Exception as e:
                                            self.update_status(f"Warning: Could not verify or read new Enquiry Number: {e}")
                                    except Exception as e:
                                        self.update_status(f"Warning: Could not fill new Enquiry details: {e}")
                                    
                                except Exception as e:
                                    self.update_status(f"Warning: Could not open Customer Enquiries: {e}")

                            else:
                                self.update_status("Warning: Customer Name not found in Excel.")
                        except Exception as e:
                            self.update_status(f"Warning: Could not add new Customer: {e}")
                            
                        continue
                        
                except Exception as row_error:
                    # अगर इस कस्टमर में कोई एरर आया है, तो इसे स्टेटस में दिखाएं और अगले कस्टमर पर चले जाएं
                    err_msg = str(row_error).split('\n')[0][:150]
                    if not err_msg.strip() or err_msg.strip() == "Message:" or err_msg.strip() == "Message: ":
                        err_msg = f"{type(row_error).__name__}: Portal is slow or element not found"
                    self.update_status(f"Error on Invoice {index + 1}: {err_msg}. Skipping to next...")
                    continue

        except Exception as e:
            self.error_occurred.emit("Processing Error", f"Error processing invoices:\n{e}")
            self.update_status("Invoice process stopped due to an error.")
        finally:
            if 'conn' in locals() and conn.is_connected():
                conn.close()

    def create_invoice_branch(self):
        self.update_status("Starting Create Invoice From Branch IDs...")
        if self.driver is None:
            self.error_occurred.emit("Error", "Please Login first!")
            return

    def check_vehicle_stock(self):
        self.update_status("Checking Vehicle Stock Availability...")
        if not hasattr(self, 'stock_window') or not self.stock_window.isVisible():
            self.stock_window = VehicleStockWindow(self)
            self.stock_window.show()
        else:
            self.stock_window.activateWindow()
            self.stock_window.raise_()
        self.update_status("Ready")

    def get_stock_transferred_report(self):
        self.update_status("Opening Stock Transferred Report...")
        if not hasattr(self, 'report_window') or not self.report_window.isVisible():
            self.report_window = StockTransferredReportWindow(self)
            self.report_window.show()
        else:
            self.report_window.activateWindow()
            self.report_window.raise_()
        self.update_status("Ready")

    def start_login_thread(self, user=None, pwd=None, otp=None):
        if isinstance(user, bool): user = None # Handle signal argument
        t = threading.Thread(target=self.login, args=(user, pwd, otp))
        t.daemon = True 
        t.start()

    def verify_login(self, uid, pwd, login_window):
        uid = uid.strip()
        pwd = pwd.strip()

        if not uid or not pwd:
             if hasattr(login_window, 'highlight_error'):
                 login_window.highlight_error("both")
             QMessageBox.warning(login_window, "Error", "User ID and Password are required.")
             return

        try:
            conn = self.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT UserID, Password, FirstName, Surname FROM Users WHERE UserID = %s", (uid,))
            row = cursor.fetchone()

            if not row:
                conn.close()
                if hasattr(login_window, 'highlight_error'):
                    login_window.highlight_error("user")
                QMessageBox.critical(login_window, "Login Failed", "User ID is incorrect or does not exist.")
                return
            if row[1] != pwd:
                conn.close()
                if hasattr(login_window, 'highlight_error'):
                    login_window.highlight_error("pass")
                QMessageBox.critical(login_window, "Login Failed", "Password is incorrect.")
                return
            
            db_uid = row[0]
            fname = row[2] if len(row) > 2 and row[2] else ""
            lname = row[3] if len(row) > 3 and row[3] else ""
            full_name = f"{fname} {lname}".strip()
            if not full_name:
                full_name = db_uid  # अगर नाम सेट नहीं है तो User ID को ही नाम मान लें
            
            if db_uid not in ["admin", "Dhaval"]:
                cursor.execute("SELECT COUNT(*) FROM UserRights WHERE UserID = %s", (db_uid,))
                if cursor.fetchone()[0] == 0:
                    conn.close()
                    QMessageBox.warning(login_window, "Access Denied", "Account inactive. No rights assigned.\nPlease contact Administrator to assign 'System Security' rights before logging in.")
                    return
                    
            conn.close()
        except Exception as e:
            QMessageBox.critical(login_window, "Database Error", str(e))
            return

        self.username = db_uid
        self.user_full_name = full_name
        login_window.accept()
        self.info_occurred.emit("Welcome", f"Welcome, {full_name}!\nLogin Successful.")

    def add_new_user_popup(self):
        dlg = AddNewUserDialog(self, parent=self.main_window)
        dlg.exec()

    def open_model_group_master(self):
        dlg = ModelGroupMasterDialog(self, parent=self.main_window)
        dlg.exec()

    def open_color_master(self):
        dlg = ColorMasterDialog(self, parent=self.main_window)
        dlg.exec()

    def open_finance_master(self):
        dlg = FinanceMasterDialog(self, parent=self.main_window)
        dlg.exec()

    def open_employee_master(self):
        dlg = EmployeeMasterDialog(self, parent=self.main_window)
        dlg.exec()

    def open_static_master(self):
        dlg = StaticMasterDialog(self, parent=self.main_window)
        dlg.exec()

    def open_hmsi_scheme_master(self):
        dlg = HMSISchemeMasterDialog(self, parent=self.main_window)
        dlg.exec()

    def open_model_master(self):
        dlg = ModelMasterDialog(self, parent=self.main_window)
        dlg.exec()

    def open_branch_selection_popup(self):
        dlg = BranchSelectionDialog(self, parent=self.main_window)
        dlg.exec()

    def open_system_security(self, preselect_user=None):
        dlg = SystemSecurityDialog(self, parent=self.main_window)
        if preselect_user:
            idx = dlg.combo_users.findText(preselect_user)
            if idx >= 0:
                dlg.combo_users.setCurrentIndex(idx)
        dlg.exec()

    def open_hirise_ids_popup(self):
        dlg = HiRiseIdsDialog(self, parent=self.main_window)
        dlg.exec()

    def check_for_updates(self):
        self.info_occurred.emit("Check Update", "You are using the latest version.\n(No updates available)")

    def update_chrome_driver(self, checked=False):
        self.update_status("Force updating Chrome Driver...")
        def task():
            try:
                import shutil
                # Purana cache delete karna
                wdm_cache = os.path.join(os.path.expanduser("~"), ".wdm")
                if os.path.exists(wdm_cache):
                    shutil.rmtree(wdm_cache)
                
                os.environ['WDM_SSL_VERIFY'] = '0'
                ChromeDriverManager().install()
                self.info_occurred.emit("Success", "Chrome Driver successfully updated to the latest compatible version!\n\nNote: Browser will not open during this update process.")
                self.update_status("Chrome Driver Update Complete.")
            except Exception as e:
                self.error_occurred.emit("Update Failed", f"Failed to update Chrome Driver:\n{e}")
                self.update_status("Chrome Driver Update Failed.")
        threading.Thread(target=task, daemon=True).start()

    def backup_database(self):
        dlg = DatabaseBackupDialog(self, parent=self.main_window)
        dlg.exec()

    def get_last_backup_date(self):
        try:
            conn = self.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT SettingValue FROM SystemSettings WHERE SettingKey='LastBackupDate'")
            row = cursor.fetchone()
            conn.close()
            return row[0] if row else "Never"
        except:
            return "Unknown"

    def update_last_backup_date(self, date_str):
        try:
            conn = self.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("REPLACE INTO SystemSettings (SettingKey, SettingValue) VALUES ('LastBackupDate', %s)", (date_str,))
            conn.commit()
            conn.close()
        except:
            pass

    def get_last_backup_path(self):
        try:
            conn = self.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT SettingValue FROM SystemSettings WHERE SettingKey='LastBackupPath'")
            row = cursor.fetchone()
            conn.close()
            return row[0] if row else ""
        except:
            return ""

    def update_last_backup_path(self, path):
        try:
            conn = self.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("REPLACE INTO SystemSettings (SettingKey, SettingValue) VALUES ('LastBackupPath', %s)", (path,))
            conn.commit()
            conn.close()
        except:
            pass

    def execute_backup(self, folder_path):
        import datetime
        timestamp = datetime.datetime.now().strftime('%d-%m-%Y_%I-%M-%S_%p')
        filename = f"HiRise_Backup_{timestamp}.sql"
        file_path = os.path.join(folder_path, filename)
        
        self.update_status("Starting database backup...")
        
        db = self.db_config['database']
        user = self.db_config['user']
        pwd = self.db_config['password']
        
        # XAMPP को सभी कॉमन ड्राइव्स (C, D, E, F) में ढूंढने का लॉजिक
        possible_paths = [
            r"C:\xampp\mysql\bin\mysqldump.exe",
            r"D:\xampp\mysql\bin\mysqldump.exe",
            r"E:\xampp\mysql\bin\mysqldump.exe",
            r"F:\xampp\mysql\bin\mysqldump.exe"
        ]
        
        mysqldump_path = "mysqldump" # Fallback
        for path in possible_paths:
            if os.path.exists(path):
                mysqldump_path = path
                break
            
        port = str(self.db_config.get('port', 3306))
        cmd = [mysqldump_path, "-h", "localhost", "-P", port, "-u", user]
        if pwd:
            cmd.append(f"-p{pwd}")
        cmd.extend([db, f"--result-file={file_path}"])
        
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
        except subprocess.CalledProcessError as e:
            err_msg = e.stderr.strip() if e.stderr else str(e)
            raise Exception(f"MySQL Backup Error:\n{err_msg}")
        except FileNotFoundError:
            raise Exception("mysqldump tool not found.\nEnsure XAMPP is installed or add 'mysql/bin' to your Windows PATH.")
            
        last_date = datetime.datetime.now().strftime('%d-%b-%Y %I:%M %p')
        self.update_last_backup_date(last_date)
        self.update_last_backup_path(folder_path)
        self.update_status("Backup Completed.")
        
        return file_path, last_date