from PyQt6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
                                QLabel, QLineEdit, QPushButton, QMessageBox, QDialog, QApplication,
                                QMenu, QMenuBar, QStatusBar, QFrame, QListWidget, QListWidgetItem, QInputDialog, QGraphicsDropShadowEffect, QTextEdit)
from PyQt6.QtCore import Qt, pyqtSlot as Slot, QSize, QTimer, QDateTime
from PyQt6.QtGui import QColor, QPixmap

from windows import ExcelVerifyDialog


class LoginWindow(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("HiRise Automation - Login")
        self.resize(400, 350)
        self.setStyleSheet("background-color: #f4f6f9;")
        
        layout = QVBoxLayout()
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(10)

        # Title
        lbl_title = QLabel("USER LOGIN")
        lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_title.setStyleSheet("font-size: 24px; font-weight: bold; color: #2c3e50; margin-bottom: 20px;")
        layout.addWidget(lbl_title)

        # Inputs
        self.e_user = QLineEdit()
        self.e_user.setPlaceholderText("User ID")
        self.e_user.setStyleSheet("padding: 10px; font-size: 14px; border: 1px solid #bdc3c7; border-radius: 4px;")
        self.e_user.returnPressed.connect(self.do_login)
        
        self.e_pass = QLineEdit()
        self.e_pass.setPlaceholderText("Password")
        self.e_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.e_pass.setStyleSheet("padding: 10px; font-size: 14px; border: 1px solid #bdc3c7; border-radius: 4px;")
        self.e_pass.returnPressed.connect(self.do_login)

        layout.addWidget(self.e_user)
        layout.addWidget(self.e_pass)

        # Buttons Layout
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)

        # Login Button
        btn_login = QPushButton("LOGIN")
        btn_login.setDefault(True)
        btn_login.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_login.setStyleSheet("""
            QPushButton { background-color: #2980b9; color: white; font-weight: bold; padding: 10px; border: 2px solid transparent; border-radius: 4px; font-size: 14px; }
            QPushButton:hover { background-color: #3498db; }
            QPushButton:focus { border: 2px solid #2c3e50; background-color: #3498db; outline: none; }
        """)
        btn_login.clicked.connect(self.do_login)
        
        shadow_login = QGraphicsDropShadowEffect(self)
        shadow_login.setBlurRadius(10)
        shadow_login.setColor(QColor(0, 0, 0, 80)) # हल्की शैडो
        shadow_login.setOffset(0, 3) # शैडो को नीचे की तरफ खिसकाना
        btn_login.setGraphicsEffect(shadow_login)
        
        btn_layout.addWidget(btn_login)
        
        # Exit Button
        btn_exit = QPushButton("EXIT")
        btn_exit.setShortcut("Esc")
        btn_exit.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_exit.setStyleSheet("""
            QPushButton { background-color: #e74c3c; color: white; font-weight: bold; padding: 10px; border: 2px solid transparent; border-radius: 4px; font-size: 14px; }
            QPushButton:hover { background-color: #c0392b; }
            QPushButton:focus { border: 2px solid #2c3e50; background-color: #c0392b; outline: none; }
        """)
        btn_exit.clicked.connect(self.reject)
        
        shadow_exit = QGraphicsDropShadowEffect(self)
        shadow_exit.setBlurRadius(10)
        shadow_exit.setColor(QColor(0, 0, 0, 80))
        shadow_exit.setOffset(0, 3)
        btn_exit.setGraphicsEffect(shadow_exit)
        
        btn_layout.addWidget(btn_exit)
        
        layout.addLayout(btn_layout)
        
        layout.addStretch()
        self.setLayout(layout)

    def do_login(self):
        # चेक करने से पहले बॉक्स का डिफ़ॉल्ट रंग वापस लाएं
        default_style = "padding: 10px; font-size: 14px; border: 1px solid #bdc3c7; border-radius: 4px;"
        self.e_user.setStyleSheet(default_style)
        self.e_pass.setStyleSheet(default_style)
        
        self.controller.verify_login(self.e_user.text(), self.e_pass.text(), self)
        
    def highlight_error(self, field_type):
        error_style = "padding: 10px; font-size: 14px; border: 2px solid #e74c3c; border-radius: 4px; color: #c0392b; background-color: #fdedec;"
        if field_type in ["user", "both"]:
            self.e_user.setStyleSheet(error_style)
            self.e_user.setFocus()
        if field_type in ["pass", "both"]:
            self.e_pass.setStyleSheet(error_style)
            self.e_pass.clear() # गलत पासवर्ड को मिटा दें ताकि यूज़र तुरंत नया टाइप कर सके
            self.e_pass.setFocus()

class MarqueeWidget(QWidget):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.label = QLabel(self)
        self.label.setStyleSheet("color: #f1c40f; font-size: 15px; font-weight: bold; letter-spacing: 1px; background: transparent;")
        self.pos_x = None
        
        # टेक्स्ट को चलाने (scroll) और समय को अपडेट करने के लिए टाइमर
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_marquee)
        self.timer.start(20) # 20 ms की स्पीड से टेक्स्ट स्लाइड होगा

    def update_marquee(self):
        if self.pos_x is None:
            self.pos_x = float(self.width())
            
        user_name = getattr(self.controller, 'user_full_name', getattr(self.controller, 'username', ''))
        if not user_name: 
            user_name = "User"
            
        current_time = QDateTime.currentDateTime().toString("dddd, dd/MM/yyyy hh:mm:ss AP")
        text = f'✨ Welcome back <span style="color: #ffffff;">{user_name}</span>. Today is <span style="color: #1dd1a1;">{current_time}</span> ✨'
        
        self.label.setText(text)
        self.label.adjustSize()
        
        self.pos_x -= 1.5 # 0.5 speed increase ki gayi hai
        if self.pos_x < -self.label.width():
            self.pos_x = float(self.width())
            
        self.label.move(int(self.pos_x), (self.height() - self.label.height()) // 2)

class DashboardWindow(QMainWindow):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.controller.main_window = self
        self.setWindowTitle("HiRise Automation Panel")
        self.resize(1200, 800)
        self.setStyleSheet("""
            QMainWindow {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #fdfbfb, stop:1 #ebedee);
                font-family: 'Segoe UI', sans-serif;
            }
        """)

        # Connect Signals
        self.controller.status_updated.connect(self.update_status_bar)
        self.controller.error_occurred.connect(self.show_error)
        self.controller.info_occurred.connect(self.show_info)
        self.controller.warning_occurred.connect(self.show_warning)
        self.controller.ask_verification.connect(self.show_excel_verify)
        self.controller.branch_updated.connect(self.update_branch_label)

        # Central Widget (Background)
        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)
        self.central_layout = QVBoxLayout(self.central_widget)
        self.central_layout.setContentsMargins(0, 0, 0, 0)
        self.central_layout.setSpacing(0)

        # Header
        header = QFrame()
        header.setStyleSheet("background-color: #2c3e50;")
        header.setFixedHeight(80)
        
        # Using HBox to put Logo on Left and Text on Right
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(20, 5, 20, 5)
        header_layout.setSpacing(15)
        
        # --- Add Logo Label ---
        self.logo_label = QLabel()
        self.logo_label.setFixedSize(60, 60)
        self.logo_label.setStyleSheet("background: transparent; border: none;")
        
        import os
        logo_base = r"E:\HIRISE BACKUP\Honda Logo"
        logo_found = False
        for ext in [".png", ".jpg", ".jpeg", ".ico"]:
            if os.path.exists(logo_base + ext):
                pixmap = QPixmap(logo_base + ext)
                if not pixmap.isNull():
                    pixmap = pixmap.scaled(60, 60, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                    self.logo_label.setPixmap(pixmap)
                    self.logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    logo_found = True
                break
        
        if logo_found:
            header_layout.addWidget(self.logo_label)

        # Title & Marquee Container
        title_layout = QVBoxLayout()
        title_layout.setSpacing(2)

        lbl_main = QLabel('<span style="color: #ff0000;">Honda</span> HI-RISE Automation')
        lbl_main.setStyleSheet("color: #ffffff; font-size: 24px; font-weight: 800; font-family: 'Segoe UI', 'Helvetica Neue', Arial, sans-serif; letter-spacing: 1px;")
        lbl_main.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        # टेक्स्ट में हल्की ड्रॉप शैडो (Drop Shadow) जोड़ना
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(8) # शैडो का फैलाव
        shadow.setColor(QColor(0, 0, 0, 150)) # हल्का काला रंग (Opacity के साथ)
        shadow.setOffset(2, 2) # X और Y दिशा में शैडो को खिसकाना
        lbl_main.setGraphicsEffect(shadow)
        
        title_layout.addWidget(lbl_main)
        
        # रनिंग मैसेज (Marquee) को हेडर में जोड़ें
        self.marquee = MarqueeWidget(self.controller)
        title_layout.addWidget(self.marquee)
        
        # Add title layout with stretch=1 so Marquee gets full remaining width
        header_layout.addLayout(title_layout, 1)
        
        self.central_layout.addWidget(header)

        # Content Area (Alerts Dashboard)
        self.content_area = QWidget()
        self.content_area.setStyleSheet("background-color: transparent;")
        
        # Layout for Content Area
        content_layout = QVBoxLayout(self.content_area)
        content_layout.setContentsMargins(40, 20, 40, 20)
        
        # Alerts Frame
        self.alerts_frame = QFrame()
        self.alerts_frame.setStyleSheet("""
            QFrame { 
                background-color: white; 
                border-radius: 15px; 
                border: 1px solid #d1d8e0;
            }
        """)
        
        alerts_layout = QVBoxLayout(self.alerts_frame)
        alerts_layout.setContentsMargins(20, 20, 20, 20)
        
        # Header for Alerts
        h_layout = QHBoxLayout()
        lbl_alert_title = QLabel("📢 Dealer Alerts & Updates")
        lbl_alert_title.setStyleSheet("font-size: 22px; font-weight: bold; color: #2c3e50; border: none; margin-bottom: 10px;")
        h_layout.addWidget(lbl_alert_title)
        h_layout.addStretch()
        
        btn_refresh = QPushButton("🔄 Refresh")
        btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_refresh.setStyleSheet("""
            QPushButton { background-color: #3498db; color: white; font-weight: bold; padding: 8px 20px; border-radius: 20px; border: none; }
            QPushButton:hover { background-color: #2980b9; }
        """)
        
        shadow_refresh = QGraphicsDropShadowEffect(self)
        shadow_refresh.setBlurRadius(10)
        shadow_refresh.setColor(QColor(0, 0, 0, 80)) 
        shadow_refresh.setOffset(0, 3)
        btn_refresh.setGraphicsEffect(shadow_refresh)
        
        btn_refresh.clicked.connect(self.load_alerts)
        h_layout.addWidget(btn_refresh)
        
        alerts_layout.addLayout(h_layout)
        
        # Alerts List
        self.alerts_list = QListWidget()
        self.alerts_list.setStyleSheet("""
            QListWidget {
                border: none;
                background-color: transparent;
                outline: none;
            }
        """)
        alerts_layout.addWidget(self.alerts_list)
        
        content_layout.addWidget(self.alerts_frame)
        self.central_layout.addWidget(self.content_area)

        # Menu Bar
        self.create_menus()

        # Status Bar
        self.status_bar = QStatusBar()
        self.status_bar.setStyleSheet("""
            QStatusBar {
                background-color: #2c3e50;
                color: white;
                font-weight: bold;
                padding: 8px;
            }
        """)
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Status: Ready")
        
        # नया "View/Copy Status" बटन 
        self.current_status_text = "Ready"
        self.btn_status_details = QPushButton("🔍 View/Copy Status")
        self.btn_status_details.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_status_details.setStyleSheet("background-color: #34495e; color: white; font-weight: bold; font-size: 12px; padding: 4px 10px; border-radius: 4px; margin-right: 15px; border: 1px solid #7f8c8d;")
        self.btn_status_details.clicked.connect(self.show_status_details)
        self.status_bar.addPermanentWidget(self.btn_status_details)
        
        self.branch_label = QPushButton("Branch: None Selected")
        self.branch_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.branch_label.setStyleSheet("color: #f39c12; font-weight: bold; font-size: 14px; padding-right: 15px; border: none; background: transparent;")
        self.branch_label.clicked.connect(self.controller.open_branch_selection_popup)
        self.status_bar.addPermanentWidget(self.branch_label)
        self.showMaximized()
        
        # Open Login Popup automatically after Dashboard loads
        QTimer.singleShot(100, self.show_login_popup)
        
        # Load Alerts
        self.load_alerts()

    def create_menus(self):
        menu = self.menuBar()
        menu.clear()
        menu.setStyleSheet("""
            QMenuBar {
                background-color: white;
                color: #333;
                font-size: 14px;
                font-weight: 600;
                border-bottom: 1px solid #ddd;
                padding: 4px;
            }
            QMenuBar::item {
                padding: 8px 15px;
                background: transparent;
                border-radius: 4px;
                margin-right: 5px;
            }
            QMenuBar::item:selected {
                background-color: #e3f2fd;
                color: #1976d2;
            }
            QMenu {
                background-color: white;
                color: #333;
                border: 1px solid #ccc;
                border-radius: 4px;
                padding: 5px;
            }
            QMenu::item {
                padding: 8px 25px;
                border-radius: 4px;
                margin: 2px;
            }
            QMenu::item:selected {
            background-color: #bbdefb;
            color: #000000;
            }
            QMenu::separator {
                height: 1px;
                background: #eee;
                margin: 5px 0;
            }
        """)

        # File
        file_menu = menu.addMenu("📁 File")
        file_menu.addAction("🏢 Change/Select Branch", self.controller.open_branch_selection_popup)
        file_menu.addAction("ℹ️ About HiRise Automation...", self.show_about)
        file_menu.addAction("🚪 Exit", self.close)

        # Master
        master_menu = menu.addMenu("🛠️ Master")
        master_menu.addAction("🏍️ Model Master", self.controller.open_model_master)
        master_menu.addAction("📑 Model Group Master", self.controller.open_model_group_master)
        master_menu.addAction("🎨 Color Master", self.controller.open_color_master)
        master_menu.addAction("💰 Finance Master", self.controller.open_finance_master)
        master_menu.addAction("👨‍💼 Employee Master", self.controller.open_employee_master)
        master_menu.addSeparator()
        master_menu.addAction("📌 Static Master", self.controller.open_static_master)
        master_menu.addAction("🎁 HMSI Scheme", self.controller.open_hmsi_scheme_master)

        # Sales Entry
        sales_menu = menu.addMenu("🛒 Sales Entry")
        sales_menu.addAction("📝 Create Enquiry", self.controller.create_enquiry)
        
        stock_menu = sales_menu.addMenu("🚚 Stock Transfer")
        stock_menu.addAction("To Odhav", self.controller.perform_stock_transfer_odhav)
        stock_menu.addAction("To Naroda", self.controller.perform_stock_transfer_naroda)
        stock_menu.addAction("To Bapunagar", self.controller.perform_stock_transfer_bapunagar)
        stock_menu.addAction("To Paldi", self.controller.perform_stock_transfer_paldi)
        stock_menu.addAction("To Saraspur", self.controller.perform_stock_transfer_saraspur)
        stock_menu.addAction("To Master Honda", self.controller.perform_stock_transfer_master_honda)
        
        sales_menu.addAction("⚡ Quick Invoice", self.controller.create_invoice)
        sales_menu.addAction("👤 Create Invoice With Single Id", self.controller.create_invoice_single)
        sales_menu.addAction("🏢 Create Invoice From Branch Id's", self.controller.create_invoice_branch)
        sales_menu.addAction("📊 Vehicle Stock Availability", self.controller.check_vehicle_stock)

        # Sales Report
        report_menu = menu.addMenu("📈 Sales Report")
        report_menu.addAction("📋 Stock Transferred Report", self.controller.get_stock_transferred_report)

        # Dashboard
        dashboard_menu = menu.addMenu("🏠 Dashboard")

        # Utility
        util_menu = menu.addMenu("⚙️ Utility")
        util_menu.addAction("👥 Manage Users (Add / Update)", self.controller.add_new_user_popup)
        util_menu.addAction("🛡️ System Security", self.controller.open_system_security)
        util_menu.addAction("🔑 HI-RISE Id's", self.controller.open_hirise_ids_popup)
        util_menu.addAction("💾 Database Backup", self.controller.backup_database)
        util_menu.addAction("🔄 Check for Updates", self.controller.check_for_updates)
        util_menu.addAction("🌐 Update Chrome Driver", self.controller.update_chrome_driver)

        # चेक करें कि क्या यूज़र के पास अलर्ट पोस्ट या डिलीट करने की परमिशन है
        can_post_alert = self.controller.has_permission("Dealer Alerts", "Post Alert")
        can_delete_alert = self.controller.has_permission("Dealer Alerts", "Delete Alert")
        
        if can_post_alert or can_delete_alert:
            util_menu.addSeparator()
            if can_post_alert:
                util_menu.addAction("📢 Post Dealer Alert", self.post_alert)
            if can_delete_alert:
                util_menu.addAction("🗑 Delete Selected Alert", self.delete_alert)

    def show_login_popup(self):
        """Show Login Dialog on top of Dashboard"""
        login_win = LoginWindow(self.controller, parent=self)
        login_win.raise_()
        login_win.activateWindow()
        if login_win.exec() != QDialog.DialogCode.Accepted:
            self.close()
        else:
            self.create_menus()
            self.setWindowTitle(f"HiRise Automation Panel  -  User: {getattr(self.controller, 'user_full_name', self.controller.username)}")
            self.show_latest_alert_popup()
            
    def show_latest_alert_popup(self):
        """लॉगिन होने के बाद डेटाबेस से सबसे नया अलर्ट पॉपअप के रूप में दिखाएं"""
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT Message, PostedDate, PostedBy FROM Alerts ORDER BY PostedDate DESC LIMIT 1")
            row = cursor.fetchone()
            conn.close()
            
            if row:
                msg, date, by = row
                try:
                    date_str = date.strftime("%d-%b-%Y %I:%M %p") if date else ""
                except:
                    date_str = str(date)
                    
                alert_text = f"👤 Posted by: {by}\n📅 Date: {date_str}\n\n{msg}"
                QMessageBox.information(self, "📢 Latest Dealer Alert", alert_text)
        except Exception:
            pass

    def load_alerts(self):
        self.alerts_list.clear()
        self.alerts_list.setSpacing(10)
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT Message, PostedDate, PostedBy FROM Alerts ORDER BY PostedDate DESC")
            rows = cursor.fetchall()
            conn.close()
            
            for row in rows:
                msg, date, by = row
                
                try:
                    date_str = date.strftime("%d-%b-%Y %I:%M %p") if date else ""
                except:
                    date_str = str(date)

                # Create Custom Card Widget
                card_widget = QWidget()
                card_layout = QVBoxLayout(card_widget)
                card_layout.setContentsMargins(5, 0, 5, 0)
                
                frame = QFrame()
                frame.setStyleSheet("""
                    QFrame {
                        background-color: #fdfdfd;
                        border: 1px solid #eaeaea;
                        border-radius: 5px;
                    }
                """)
                frame_layout = QVBoxLayout(frame)
                frame_layout.setContentsMargins(15, 10, 15, 10)
                
                # Header HTML
                header_html = f"""
                <table width='100%' cellspacing='0' cellpadding='0'>
                    <tr>
                        <td style='font-size: 14px; font-weight: bold; color: #4a4a4a; padding: 0px;'>👤 {by}</td>
                        <td style='font-size: 12px; color: #999; text-align: right; padding: 0px;'>📅 {date_str}</td>
                    </tr>
                </table>
                """
                lbl_header = QLabel(header_html)
                lbl_header.setStyleSheet("border: none; background: transparent; border-bottom: 1px solid #f0f0f0; padding-bottom: 2px; margin-bottom: 2px;")
                frame_layout.addWidget(lbl_header)
                
                # Message Label
                lbl_msg = QLabel(msg)
                lbl_msg.setWordWrap(True)
                lbl_msg.setStyleSheet("font-size: 14px; color: #333; border: none; background: transparent; padding-top: 5px;")
                frame_layout.addWidget(lbl_msg)
                
                card_layout.addWidget(frame)

                # List Item
                item = QListWidgetItem(self.alerts_list)
                # Estimate height based on text length
                lines = (len(msg) // 80) + 1
                height = 80 + (lines * 20)
                item.setSizeHint(QSize(0, height))
                
                self.alerts_list.addItem(item)
                self.alerts_list.setItemWidget(item, card_widget)
                
                # Store data for deletion
                item.setData(Qt.ItemDataRole.UserRole, msg)

        except Exception as e:
            self.alerts_list.addItem(f"Error loading alerts: {e}")

    def post_alert(self):
        text, ok = QInputDialog.getMultiLineText(self, "Post New Alert", "Enter Message:")
        if ok and text.strip():
            try:
                conn = self.controller.get_db_connection()
                cursor = conn.cursor()
                cursor.execute("INSERT INTO Alerts (Message, PostedDate, PostedBy) VALUES (%s, NOW(), %s)", (text.strip(), self.controller.username))
                conn.commit()
                conn.close()
                self.load_alerts()
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))

    def delete_alert(self):
        row = self.alerts_list.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Select Alert", "Please select an alert to delete.")
            return
            
        if QMessageBox.question(self, "Confirm", "Delete this alert?") == QMessageBox.StandardButton.Yes:
            try:
                # Simple deletion by matching text (assuming unique enough for now)
                item_text = self.alerts_list.item(row).data(Qt.ItemDataRole.UserRole)
                conn = self.controller.get_db_connection()
                cursor = conn.cursor()
                cursor.execute("DELETE FROM Alerts WHERE Message = %s", (item_text,))
                conn.commit()
                conn.close()
                self.load_alerts()
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))

    def show_about(self):
        QMessageBox.about(self, "About HiRise Automation",
                          "HiRise Automation System\n\n"
                          "Version: 1.0\n"
                          "Developed by: Dhaval Solanki\n"
                          "Mobile: 8511872896\n"
                          "Email: mansi.hirisewings@gmail.com\n\n"
                          "© 2026 All Rights Reserved.")

    @Slot(str)
    def update_status_bar(self, msg):
        self.current_status_text = msg
        self.status_bar.showMessage(f"Status: {msg}")
        
        # अगर एरर या वार्निंग हो तो बटन को लाल रंग (Red) में बदल दें
        if "error" in msg.lower() or "warning" in msg.lower() or "failed" in msg.lower() or "stopped" in msg.lower():
            self.btn_status_details.setStyleSheet("background-color: #c0392b; color: white; font-weight: bold; font-size: 12px; padding: 4px 10px; border-radius: 4px; margin-right: 15px; border: 1px solid white;")
        else:
            self.btn_status_details.setStyleSheet("background-color: #34495e; color: white; font-weight: bold; font-size: 12px; padding: 4px 10px; border-radius: 4px; margin-right: 15px; border: 1px solid #7f8c8d;")

    def show_status_details(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Status Details")
        dlg.resize(600, 400)
        layout = QVBoxLayout(dlg)
        
        lbl = QLabel("Full Status Message:")
        lbl.setStyleSheet("font-weight: bold; font-size: 14px;")
        layout.addWidget(lbl)
        
        text_edit = QTextEdit()
        text_edit.setPlainText(self.current_status_text)
        text_edit.setReadOnly(True)
        text_edit.setStyleSheet("font-size: 13px; background-color: #fdfdfd; border: 1px solid #ccc; border-radius: 4px; padding: 5px;")
        layout.addWidget(text_edit)
        
        btn_layout = QHBoxLayout()
        btn_copy = QPushButton("📋 Copy to Clipboard")
        btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_copy.setStyleSheet("background-color: #27ae60; color: white; font-weight: bold; padding: 6px 15px; border-radius: 4px;")
        
        def copy_text():
            QApplication.clipboard().setText(self.current_status_text)
            btn_copy.setText("✔ Copied!")
            
        btn_copy.clicked.connect(copy_text)
        
        btn_close = QPushButton("Close")
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.setStyleSheet("background-color: #7f8c8d; color: white; font-weight: bold; padding: 6px 15px; border-radius: 4px;")
        btn_close.clicked.connect(dlg.accept)
        
        btn_layout.addStretch()
        btn_layout.addWidget(btn_copy)
        btn_layout.addWidget(btn_close)
        layout.addLayout(btn_layout)
        
        dlg.exec()

    @Slot(str, str)
    def update_branch_label(self, name, code):
        self.branch_label.setText(f"Branch: {name} ({code})")

    @Slot(str, str)
    def show_error(self, title, msg):
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.resize(700, 450)
        layout = QVBoxLayout(dlg)
        
        lbl_title = QLabel(f"❌ {title}")
        lbl_title.setStyleSheet("font-size: 16px; font-weight: bold; color: #c0392b;")
        layout.addWidget(lbl_title)
        
        text_edit = QTextEdit()
        text_edit.setPlainText(msg)
        text_edit.setReadOnly(True)
        text_edit.setStyleSheet("font-size: 13px; background-color: #fdfdfd; border: 1px solid #ccc; border-radius: 4px; padding: 5px;")
        layout.addWidget(text_edit)
        
        btn_layout = QHBoxLayout()
        btn_copy = QPushButton("📋 Copy Error")
        btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_copy.setStyleSheet("background-color: #27ae60; color: white; font-weight: bold; padding: 6px 15px; border-radius: 4px;")
        
        def copy_err_text():
            QApplication.clipboard().setText(msg)
            btn_copy.setText("✔ Copied!")
            
        btn_copy.clicked.connect(copy_err_text)
        
        btn_close = QPushButton("OK")
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.setStyleSheet("background-color: #34495e; color: white; font-weight: bold; padding: 6px 15px; border-radius: 4px;")
        btn_close.clicked.connect(dlg.accept)
        
        btn_layout.addStretch()
        btn_layout.addWidget(btn_copy)
        btn_layout.addWidget(btn_close)
        layout.addLayout(btn_layout)
        
        dlg.exec()

    @Slot(str, str)
    def show_info(self, title, msg):
        QMessageBox.information(self, title, msg)

    @Slot(str, str)
    def show_warning(self, title, msg):
        QMessageBox.warning(self, title, msg)

    @Slot(object, object, bool)
    def show_excel_verify(self, df, callback, show_ordering):
        dlg = ExcelVerifyDialog(df, callback, show_ordering, self)
        dlg.exec()