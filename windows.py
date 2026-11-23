from PyQt6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
                                QLabel, QLineEdit, QPushButton, QMessageBox, QTableWidget, QApplication,
                                QTableWidgetItem, QHeaderView, QDialog, QComboBox, QFileDialog, 
                                QAbstractItemView, QGridLayout, 
                                QCheckBox, QGroupBox, QStyle, QRadioButton,
                                QDateEdit, QTabWidget, QMenu, QFrame, QTextEdit, QScrollArea, 
                                QStyledItemDelegate)
from PyQt6.QtCore import Qt, pyqtSignal as Signal, QObject, QThread, QTimer, QEvent, QDate, QSize
from PyQt6.QtGui import QColor, QBrush, QFont

def show_error_message(parent, message, title="Error"):
    """Helper to show copyable error message"""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Critical)
    box.setWindowTitle(title)
    box.setText(str(message))
    box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    copy_btn = box.addButton("Copy Error", QMessageBox.ButtonRole.ActionRole)
    box.addButton(QMessageBox.StandardButton.Ok)
    box.exec()
    if box.clickedButton() == copy_btn:
        QApplication.clipboard().setText(str(message))

class ExcelVerifyDialog(QDialog):
    def __init__(self, df, callback, show_ordering=False, parent=None):
        super().__init__(parent)
        self.df = df
        self.callback = callback
        self.show_ordering = show_ordering
        self.setWindowTitle("Verify Excel Data")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMaximizeButtonHint | Qt.WindowType.WindowMinimizeButtonHint)
        self.resize(1000, 600)
        
        self.setStyleSheet("""
            QDialog { background-color: #f4f6f9; font-family: 'Segoe UI', sans-serif; }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 50)  # Taskbar के पीछे छिपने से रोकने के लिए bottom margin बढ़ाया
        layout.setSpacing(15)
        
        top_layout = QHBoxLayout()
        if self.show_ordering:
            lbl_info = QLabel("📄 Please verify the data below before processing.\n💡 Tip: Click on the 'Select / Order' column cells to sequence which invoices to create first.\n(If none are selected, all will be processed in the default order.)")
        else:
            lbl_info = QLabel("📄 Please verify the data below before processing:")
        lbl_info.setStyleSheet("color: #2c3e50; font-weight: bold; font-size: 14px; background-color: #e8f4f8; padding: 12px; border-radius: 6px; border-left: 5px solid #3498db;")
        top_layout.addWidget(lbl_info)

        self.branch_col_idx = -1
        for idx, col in enumerate(df.columns):
            if "branch" in str(col).lower():
                self.branch_col_idx = idx
                break
                
        if self.branch_col_idx != -1:
            top_layout.addStretch()
            lbl_filter = QLabel("🔍 Filter by Branch:")
            lbl_filter.setStyleSheet("font-weight: bold; color: #2c3e50; font-size: 14px;")
            top_layout.addWidget(lbl_filter)
            
            self.cb_branch_filter = QComboBox()
            self.cb_branch_filter.setItemDelegate(QStyledItemDelegate())
            self.cb_branch_filter.setStyleSheet("""
                QComboBox { padding: 6px 10px; border: 1px solid #bdc3c7; border-radius: 4px; min-width: 150px; font-size: 13px; background-color: white; color: black; }
                QComboBox:hover { border: 1px solid #3498db; }
                QComboBox QAbstractItemView { background-color: white; color: black; selection-background-color: #bbdefb; selection-color: black; outline: 0px; border: 1px solid #ccc; }
                QComboBox QAbstractItemView::item { padding: 5px; min-height: 25px; }
                QComboBox QAbstractItemView::item:selected, QComboBox QAbstractItemView::item:hover { background-color: #bbdefb; color: black; }
            """)
            branches = sorted([str(val).strip() for val in df.iloc[:, self.branch_col_idx].dropna().unique() if str(val).strip()])
            if len(branches) > 1:
                self.cb_branch_filter.addItem("All Branches")
            self.cb_branch_filter.addItems(branches)
            self.cb_branch_filter.currentTextChanged.connect(self.filter_table)
            top_layout.addWidget(self.cb_branch_filter)
            
        layout.addLayout(top_layout)
        
        self.table = QTableWidget()
        if self.show_ordering:
            self.table.setColumnCount(len(df.columns) + 1)
            self.table.setHorizontalHeaderLabels(["Select / Order"] + df.columns.astype(str).tolist())
        else:
            self.table.setColumnCount(len(df.columns))
            self.table.setHorizontalHeaderLabels(df.columns.astype(str).tolist())
            
        self.table.setRowCount(len(df))
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setStyleSheet("""
            QTableWidget { background-color: white; border: 1px solid #bdc3c7; border-radius: 4px; font-size: 13px; gridline-color: #ecf0f1; }
            QHeaderView::section { background-color: #2c3e50; color: white; padding: 10px; font-weight: bold; border: none; border-right: 1px solid #34495e; }
            QTableWidget::item { padding: 5px; }
            QTableWidget::item:hover { background-color: #3498db; color: white; } /* Darker blue hover with white text */
        """)
        
        df_display = df.reset_index(drop=True).fillna("")
        for i, row_data in df_display.iterrows():
            col_offset = 0
            
            # Determine alternating background color for the row
            if i % 2 == 0:
                row_background_color = QColor("white")
            else:
                row_background_color = QColor("#f0f8ff") # Alice Blue - a very light blue

            if self.show_ordering:
                order_item = QTableWidgetItem("")
                order_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                order_item.setBackground(QBrush(row_background_color)) # Use alternating color
                self.table.setItem(i, 0, order_item)
                col_offset = 1
            
            for j, val in enumerate(row_data):
                item = QTableWidgetItem(str(val))
                item.setBackground(QBrush(row_background_color)) # Use alternating color
                self.table.setItem(i, j + col_offset, item)
        
        self.table.resizeColumnsToContents()
        if self.show_ordering:
            self.table.setColumnWidth(0, 110)
        layout.addWidget(self.table)
        
        self.selection_counter = 1
        self.selected_rows = {}
        if self.show_ordering:
            self.table.cellClicked.connect(self.on_cell_clicked)

        btn_layout = QHBoxLayout()
        
        self.lbl_total = QLabel(f"📊 Total Records: {len(df)}")
        self.lbl_total.setStyleSheet("font-weight: bold; color: #2c3e50; font-size: 15px; padding: 5px;")
        btn_layout.addWidget(self.lbl_total)
        btn_layout.addStretch()
        
        btn_cancel = QPushButton("❌ Cancel")
        btn_cancel.setShortcut("Esc")
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.setStyleSheet("""
            QPushButton { background-color: #e74c3c; color: white; padding: 8px 20px; border-radius: 4px; font-weight: bold; font-size: 13px; }
            QPushButton:hover { background-color: #c0392b; }
        """)
        btn_cancel.clicked.connect(self.reject)
        
        btn_confirm = QPushButton("✔ Confirm & Process")
        btn_confirm.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_confirm.setStyleSheet("""
            QPushButton { background-color: #27ae60; color: white; padding: 8px 20px; border-radius: 4px; font-weight: bold; font-size: 13px; }
            QPushButton:hover { background-color: #219a52; }
        """)
        btn_confirm.clicked.connect(self.on_confirm)
        
        btn_layout.addWidget(btn_confirm)
        btn_layout.addWidget(btn_cancel)
        layout.addLayout(btn_layout)

    def on_cell_clicked(self, row, col):
        if not self.show_ordering: return
        if col == 0:
            item = self.table.item(row, 0)
            if row in self.selected_rows:
                removed_order = self.selected_rows.pop(row)
                item.setText("")

                # Determine and restore the correct alternating background color for the entire row
                if row % 2 == 0:
                    row_background_color = QColor("white")
                else:
                    row_background_color = QColor("#f0f8ff") # Alice Blue

                for c in range(self.table.columnCount()):
                    cell_item = self.table.item(row, c)
                    if cell_item:
                        cell_item.setBackground(QBrush(row_background_color))
                        cell_item.setForeground(QBrush(QColor("black")))

                # Reset font and color for the 'Select / Order' cell
                font = QFont()
                font.setBold(False)
                item.setFont(font)
                
                for r, order in list(self.selected_rows.items()):
                    if order > removed_order:
                        self.selected_rows[r] = order - 1
                        self.table.item(r, 0).setText(f"✔ {self.selected_rows[r]}")
                        
                self.selection_counter -= 1
            else:
                self.selected_rows[row] = self.selection_counter
                item.setText(f"✔ {self.selection_counter}")
                for c in range(self.table.columnCount()):
                    cell_item = self.table.item(row, c)
                    if cell_item:
                        cell_item.setBackground(QBrush(QColor("#27ae60"))) # Green
                        cell_item.setForeground(QBrush(QColor("white")))   # White text

                font = QFont()
                font.setBold(True)
                item.setFont(font)
                self.selection_counter += 1

    def filter_table(self, selected_branch):
        if self.branch_col_idx == -1: return
        
        col_offset = 1 if self.show_ordering else 0
        table_branch_col = self.branch_col_idx + col_offset
        
        visible_count = 0
        for row in range(self.table.rowCount()):
            item = self.table.item(row, table_branch_col)
            if item:
                val = item.text().strip()
                if selected_branch == "All Branches" or val.lower() == selected_branch.lower():
                    self.table.setRowHidden(row, False)
                    visible_count += 1
                else:
                    self.table.setRowHidden(row, True)
                    
        if hasattr(self, 'lbl_total'):
            self.lbl_total.setText(f"📊 Total Records: {visible_count}")

    def on_confirm(self):
        import pandas as pd # <-- BUG FIX: Dynamic Import (Prevent Crash)
        if self.show_ordering and self.selected_rows:
            # 1. जो टिक किए गए हैं, उन्हें टिक के क्रम में लें
            sorted_ticked_indices = sorted(self.selected_rows.keys(), key=lambda r: self.selected_rows[r])
            ticked_df = self.df.iloc[sorted_ticked_indices].copy()
            # 2. जो टिक नहीं किए गए हैं, उन्हें एक्सेल के ऑरिजिनल क्रम में लें
            all_indices = set(range(len(self.df)))
            unticked_indices = sorted(list(all_indices - set(self.selected_rows.keys())))
            unticked_df = self.df.iloc[unticked_indices].copy()
            # 3. दोनों को जोड़ दें
            final_df = pd.concat([ticked_df, unticked_df], ignore_index=True)
        else:
            final_df = self.df.copy()
            
            # Filter Check: Agar specific branch filter ki gayi hai to usko top par le aao
            if hasattr(self, 'cb_branch_filter') and self.cb_branch_filter.currentText() != "All Branches":
                selected_branch = self.cb_branch_filter.currentText().strip()
                if self.branch_col_idx != -1:
                    branch_col_name = final_df.columns[self.branch_col_idx]
                    mask = final_df[branch_col_name].astype(str).str.strip().str.lower() == selected_branch.lower()
                    top_df = final_df[mask]
                    bottom_df = final_df[~mask]
                    final_df = pd.concat([top_df, bottom_df], ignore_index=True)

        self.accept()
        self.callback(final_df)

class AddNewUserDialog(QDialog):
    def __init__(self, controller, default_tab=0, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("User Management")
        self.resize(450, 350)
        self.setStyleSheet("""
            QDialog { background-color: #f0f4f8; font-family: 'Segoe UI', sans-serif; }
            QLabel { font-size: 13px; color: #2c3e50; font-weight: 600; }
            QLineEdit { padding: 8px 12px; font-size: 13px; border: 1.5px solid #cbd5e1; border-radius: 6px; background-color: #ffffff; color: #1e293b; }
            QLineEdit:focus { border: 1.5px solid #3498db; background-color: #f8fafc; }
            QLineEdit:read-only { background-color: #e2e8f0; color: #64748b; }
            QPushButton { color: white; padding: 8px 15px; border-radius: 6px; font-weight: bold; font-size: 13px; }
            QPushButton:hover { opacity: 0.9; }
            QFrame#Card { background-color: white; border-radius: 8px; border: 1px solid #cbd5e1; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)
        
        lbl_title = QLabel("👤 User Management")
        lbl_title.setStyleSheet("font-size: 20px; font-weight: 800; color: #1e293b; margin-bottom: 5px;")
        lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(lbl_title)
        
        card = QFrame()
        card.setObjectName("Card")
        card_layout = QGridLayout(card)
        card_layout.setSpacing(12)
        card_layout.setContentsMargins(20, 25, 20, 25)
        
        lbl_uid = QLabel("User ID (F2):")
        self.e_uid = QLineEdit()
        card_layout.addWidget(lbl_uid, 0, 0)
        card_layout.addWidget(self.e_uid, 0, 1)
        
        lbl_fname = QLabel("First Name:")
        self.e_fname = QLineEdit()
        card_layout.addWidget(lbl_fname, 1, 0)
        card_layout.addWidget(self.e_fname, 1, 1)
        
        lbl_lname = QLabel("Surname:")
        self.e_lname = QLineEdit()
        card_layout.addWidget(lbl_lname, 2, 0)
        card_layout.addWidget(self.e_lname, 2, 1)
        
        lbl_mobile = QLabel("Mobile No:")
        self.e_mobile = QLineEdit()
        card_layout.addWidget(lbl_mobile, 3, 0)
        card_layout.addWidget(self.e_mobile, 3, 1)
        
        lbl_pwd = QLabel("Password:")
        self.e_pwd = QLineEdit()
        self.e_pwd.setEchoMode(QLineEdit.EchoMode.Password)
        card_layout.addWidget(lbl_pwd, 4, 0)
        card_layout.addWidget(self.e_pwd, 4, 1)
        
        layout.addWidget(card)
        
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)
        
        self.btn_add = QPushButton("➕ Add")
        self.btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add.setStyleSheet("""
            QPushButton { background-color: #3498db; }
            QPushButton:disabled { background-color: #a0cfee; color: #ffffff; }
        """)
        self.btn_add.clicked.connect(self.action_add)
        
        self.btn_edit = QPushButton("✏ Edit")
        self.btn_edit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_edit.setStyleSheet("""
            QPushButton { background-color: #f39c12; }
            QPushButton:disabled { background-color: #fadcb3; color: #ffffff; }
        """)
        self.btn_edit.clicked.connect(self.action_edit)
        
        self.btn_save = QPushButton("💾 Save")
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.setStyleSheet("""
            QPushButton { background-color: #27ae60; }
            QPushButton:disabled { background-color: #a8dcb9; color: #ffffff; }
        """)
        self.btn_save.clicked.connect(self.save_user)
        
        self.btn_exit = QPushButton("🚪 Exit")
        self.btn_exit.setShortcut("Esc")
        self.btn_exit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_exit.setStyleSheet("background-color: #7f8c8d;")
        self.btn_exit.clicked.connect(self.close)
        
        btn_layout.addWidget(self.btn_add)
        btn_layout.addWidget(self.btn_edit)
        btn_layout.addWidget(self.btn_save)
        btn_layout.addWidget(self.btn_exit)
        
        layout.addLayout(btn_layout)
        layout.addStretch()
        
        self.is_edit = False
        self.set_fields_locked(True)

    def set_fields_locked(self, locked):
        self.e_uid.setReadOnly(locked)
        self.e_fname.setReadOnly(locked)
        self.e_lname.setReadOnly(locked)
        self.e_mobile.setReadOnly(locked)
        self.e_pwd.setReadOnly(locked)
        if locked:
            self.e_pwd.setPlaceholderText("")
        else:
            if self.is_edit:
                self.e_pwd.setPlaceholderText("Leave blank to keep existing password")
            else:
                self.e_pwd.setPlaceholderText("Enter new password")
                
        self.btn_save.setEnabled(not locked)
        self.btn_add.setEnabled(locked)
        self.btn_edit.setEnabled(locked)

    def action_add(self):
        self.is_edit = False
        self.e_uid.clear()
        self.e_fname.clear()
        self.e_lname.clear()
        self.e_mobile.clear()
        self.e_pwd.clear()
        self.set_fields_locked(False)
        self.e_uid.setFocus()

    def action_edit(self):
        if not self.e_uid.text().strip():
            QMessageBox.warning(self, "Action Required", "Please select a user first (Press F2 in User ID box).")
            return
            
        self.is_edit = True
        self.set_fields_locked(False)
        self.e_uid.setReadOnly(True)  # User ID humesha lock rahega update ke dauran
        self.e_fname.setFocus()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_F2 and self.e_uid.hasFocus():
            self.show_user_list(open_rights=False)
        else:
            super().keyPressEvent(event)

    def show_user_list(self, open_rights=False):
        dlg = QDialog(self)
        dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowType.Tool)
        dlg.setWindowTitle("Select User to Edit")
        dlg.resize(500, 350)
        l = QVBoxLayout(dlg)
        
        table = QTableWidget()
        table.setColumnCount(4)
        table.setHorizontalHeaderLabels(["User ID", "First Name", "Surname", "Mobile No"])
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setStyleSheet("QTableWidget { background-color: white; border: 1px solid #bdc3c7; } QHeaderView::section { background-color: #34495e; color: white; padding: 5px; font-weight: bold; }")
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        l.addWidget(table)
        
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT UserID, FirstName, Surname, MobileNo FROM Users")
            rows = cursor.fetchall()
            conn.close()
            table.setRowCount(len(rows))
            for i, r in enumerate(rows):
                for j in range(4):
                    table.setItem(i, j, QTableWidgetItem(str(r[j] if r[j] else "")))
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))
            
        def select():
            row = table.currentRow()
            if row >= 0:
                self.is_edit = False
                self.e_uid.setText(table.item(row, 0).text())
                self.e_fname.setText(table.item(row, 1).text())
                self.e_lname.setText(table.item(row, 2).text())
                self.e_mobile.setText(table.item(row, 3).text())
                self.e_pwd.clear()
                self.set_fields_locked(True)
                dlg.accept()
                
                if open_rights:
                    self.controller.open_system_security(preselect_user=table.item(row, 0).text())
                
        table.doubleClicked.connect(select)
        dlg.exec()

    def save_user(self):
        # --- DYNAMIC PERMISSION CHECK ---
        if not self.controller.has_permission("System Security", "Manage User Rights") and self.controller.username not in ["admin", "Dhaval"]:
            QMessageBox.critical(self, "Access Denied", "Only Administrator or authorized users can manage users!")
            return
            
        if self.e_uid.isReadOnly() and not self.is_edit:
            QMessageBox.warning(self, "Action Required", "Please click 'Add' or 'Edit' to start.")
            return
            
        uid = self.e_uid.text().strip()
        fname = self.e_fname.text().strip()
        lname = self.e_lname.text().strip()
        mobile = self.e_mobile.text().strip()
        pwd = self.e_pwd.text().strip()
            
        if not uid or not fname or not lname or not mobile:
            QMessageBox.warning(self, "Error", "All fields except password are required.")
            return
            
        if not self.is_edit and not pwd:
            QMessageBox.warning(self, "Error", "Password is required for new users.")
            return
            
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            
            if self.is_edit:
                if pwd:
                    cursor.execute("UPDATE Users SET FirstName=%s, Surname=%s, MobileNo=%s, Password=%s WHERE UserID=%s", (fname, lname, mobile, pwd, uid))
                else:
                    cursor.execute("UPDATE Users SET FirstName=%s, Surname=%s, MobileNo=%s WHERE UserID=%s", (fname, lname, mobile, uid))
                msg = "User updated successfully!"
                was_new = False
            else:
                cursor.execute("SELECT UserID FROM Users WHERE UserID=%s", (uid,))
                if cursor.fetchone():
                    QMessageBox.warning(self, "Error", "User ID already exists!")
                    conn.close()
                    return
                cursor.execute("INSERT INTO Users (UserID, Password, FirstName, Surname, MobileNo) VALUES (%s, %s, %s, %s, %s)", (uid, pwd, fname, lname, mobile))
                msg = "User added successfully!\nRedirecting to System Security to assign rights."
                was_new = True
                
            conn.commit()
            conn.close()
            QMessageBox.information(self, "Success", msg)
            
            self.set_fields_locked(True)
            self.e_uid.clear()
            self.e_fname.clear()
            self.e_lname.clear()
            self.e_mobile.clear()
            self.e_pwd.clear()
            
            if was_new:
                self.accept()
                self.controller.open_system_security(preselect_user=uid)
                
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))

class MasterDialogBase(QDialog):
    def __init__(self, controller, title, table_name, col_code, col_name, lbl_code, lbl_name, parent=None, col_extra=None, lbl_extra=None):
        super().__init__(parent)
        self.controller = controller
        self.table_name = table_name
        self.col_code = col_code
        self.col_name = col_name
        self.lbl_code = lbl_code
        self.lbl_name = lbl_name
        self.col_extra = col_extra
        self.lbl_extra = lbl_extra
        self.setWindowTitle(title)
        self.resize(750 if self.col_extra else 600, 500)
        self.setStyleSheet("background-color: #f4f6f9; font-family: 'Segoe UI', sans-serif;")
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)
        
        lbl_title = QLabel(title)
        lbl_title.setStyleSheet("font-size: 24px; font-weight: bold; color: #2c3e50;")
        lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(lbl_title)
        
        self.table = QTableWidget()
        headers = [lbl_code, lbl_name]
        if self.col_extra:
            headers.append(self.lbl_extra)
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setStyleSheet("""
            QTableWidget { background-color: white; border: 1px solid #bdc3c7; border-radius: 4px; font-size: 13px; }
            QHeaderView::section { background-color: #34495e; color: white; padding-top: 6px; padding-bottom: 30px; font-weight: bold; border: none; }
            QTableWidget::item { padding: 5px; }
            QTableWidget::item:selected { background-color: #3498db; color: white; }
        """)
        
        # --- Freeze Search Bar inside Header ---
        header = self.table.horizontalHeader()
        header.setFixedHeight(65)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 150)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        if self.col_extra:
            header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
            
        header.installEventFilter(self)
        self.table.horizontalScrollBar().valueChanged.connect(self.update_search_geometries)
        header.sectionResized.connect(self.update_search_geometries)
        
        layout.addWidget(self.table)
        
        self.header_widgets = {}
        search_style = """
            QLineEdit { 
                border: 1px solid #bdc3c7; 
                padding: 2px 5px; 
                background-color: #ffffff; 
                color: #2c3e50;
                font-size: 12px;
                min-height: 22px;
                border-radius: 3px;
            }
            QLineEdit:focus {
                border: 1.5px solid #3498db;
            }
        """
        
        self.search_code = QLineEdit(header)
        self.search_code.setPlaceholderText(f"🔍 Search {self.lbl_code}...")
        self.search_code.setStyleSheet(search_style)
        self.search_code.textChanged.connect(self.filter_data)
        self.header_widgets[0] = self.search_code
        
        self.search_name = QLineEdit(header)
        self.search_name.setPlaceholderText(f"🔍 Search {self.lbl_name}...")
        self.search_name.setStyleSheet(search_style)
        self.search_name.textChanged.connect(self.filter_data)
        self.header_widgets[1] = self.search_name
        
        self.search_extra = None
        if self.col_extra:
            self.search_extra = QLineEdit(header)
            self.search_extra.setPlaceholderText(f"🔍 Search {self.lbl_extra}...")
            self.search_extra.setStyleSheet(search_style)
            self.search_extra.textChanged.connect(self.filter_data)
            self.header_widgets[2] = self.search_extra
        
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)
        btn_layout.addStretch()
        
        self.btn_add = QPushButton("➕ Add")
        self.btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add.setStyleSheet("""
            QPushButton { background-color: #3498db; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #a0cfee; color: #ffffff; }
        """)
        self.btn_add.clicked.connect(self.action_add)

        self.btn_edit = QPushButton("✏ Edit")
        self.btn_edit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_edit.setStyleSheet("""
            QPushButton { background-color: #f39c12; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #fadcb3; color: #ffffff; }
        """)
        self.btn_edit.clicked.connect(self.action_edit)

        self.btn_save = QPushButton("💾 Save")
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.setStyleSheet("""
            QPushButton { background-color: #27ae60; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #a8dcb9; color: #ffffff; }
        """)
        self.btn_save.clicked.connect(self.save_changes)
        
        self.btn_cancel = QPushButton("↩ Cancel")
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.setStyleSheet("""
            QPushButton { background-color: #95a5a6; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #d5dbdb; color: #ffffff; }
        """)
        self.btn_cancel.clicked.connect(self.action_cancel)

        self.btn_del = QPushButton("❌ Delete")
        self.btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_del.setStyleSheet("""
            QPushButton { background-color: #e74c3c; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #f5b7b1; color: #ffffff; }
        """)
        self.btn_del.clicked.connect(self.delete_record)
        
        self.btn_exit = QPushButton("🚪 Exit")
        self.btn_exit.setShortcut("Esc")
        self.btn_exit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_exit.setStyleSheet("""
            QPushButton { background-color: #7f8c8d; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #bdc3c7; color: #ffffff; }
        """)
        self.btn_exit.clicked.connect(self.close)
        
        btn_layout.addWidget(self.btn_add)
        btn_layout.addWidget(self.btn_edit)
        btn_layout.addWidget(self.btn_save)
        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_del)
        btn_layout.addWidget(self.btn_exit)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)
        
        self.set_fields_locked(True)
        QTimer.singleShot(50, self.load_data)

    def eventFilter(self, source, event):
        if hasattr(self, 'table') and source == self.table.horizontalHeader() and event.type() == QEvent.Type.Resize:
            self.update_search_geometries()
        return super().eventFilter(source, event)

    def showEvent(self, event):
        super().showEvent(event)
        self.update_search_geometries()

    def update_search_geometries(self):
        if not hasattr(self, 'table') or not hasattr(self, 'header_widgets'):
            return
        header = self.table.horizontalHeader()
        h = header.height()
        widget_h = 26
        widget_y = h - widget_h - 4
        for col, widget in self.header_widgets.items():
            if self.table.isColumnHidden(col) or header.sectionSize(col) <= 0:
                widget.hide()
                continue
            x = header.sectionViewportPosition(col)
            w = header.sectionSize(col)
            widget.setGeometry(x + 4, widget_y, w - 8, widget_h)
            widget.show()
            widget.raise_()

    # --- DYNAMIC PERMISSION HELPER ---
    def check_permission(self, permission):
        return self.controller.has_permission(self.windowTitle(), permission)

    def set_fields_locked(self, locked):
        if locked:
            self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            self.table.setStyleSheet("""
                QTableWidget { background-color: #f4f6f9; color: #7f8c8d; border: 1px solid #bdc3c7; border-radius: 4px; font-size: 13px; }
                QHeaderView::section { background-color: #34495e; color: white; padding-top: 6px; padding-bottom: 30px; font-weight: bold; border: none; }
                QTableWidget::item { padding: 5px; }
                QTableWidget::item:selected { background-color: #bdc3c7; color: black; }
            """)
        else:
            self.table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed)
            self.table.setStyleSheet("""
                QTableWidget { background-color: white; color: black; border: 1.5px solid #3498db; border-radius: 4px; font-size: 13px; }
                QHeaderView::section { background-color: #34495e; color: white; padding-top: 6px; padding-bottom: 30px; font-weight: bold; border: none; }
                QTableWidget::item { padding: 5px; }
                QTableWidget::item:selected { background-color: #3498db; color: white; }
            """)
            
        self.btn_save.setEnabled(not locked)
        self.btn_cancel.setEnabled(not locked)
        
        self.btn_add.setEnabled(locked)
        self.btn_edit.setEnabled(locked)
        self.btn_del.setEnabled(locked)
        self.btn_exit.setEnabled(locked)

    def action_add(self):
        if not self.check_permission("Add"):
            QMessageBox.critical(self, "Access Denied", f"You don't have permission to Add data in {self.windowTitle()}.")
            return
        self.set_fields_locked(False)
        
        # Sabhi existing records ko lock kar do taaki 'Add' ke waqt wo edit na ho sakein
        for r in range(self.table.rowCount()):
            for c in range(self.table.columnCount()):
                item = self.table.item(r, c)
                if item:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    
        row = self.table.rowCount()
        self.table.insertRow(row)
        
        item_code = QTableWidgetItem("")
        item_name = QTableWidgetItem("")
        self.table.setItem(row, 0, item_code)
        self.table.setItem(row, 1, item_name)
        if self.col_extra:
            self.table.setItem(row, 2, QTableWidgetItem(""))
        
        self.table.scrollToBottom()
        col_to_edit = 1 if self.table.isColumnHidden(0) else 0
        self.table.setCurrentCell(row, col_to_edit)
        target_item = self.table.item(row, col_to_edit)
        if target_item:
            self.table.editItem(target_item)

    def action_edit(self):
        if not self.check_permission("Edit"):
            QMessageBox.critical(self, "Access Denied", f"You don't have permission to Edit data in {self.windowTitle()}.")
            return
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Action Required", "Please select a valid record to edit.")
            return
        self.set_fields_locked(False)
        
        # Sirf selected row ko chhodkar baki sab lock kar do taaki galti se dusra data edit na ho
        for r in range(self.table.rowCount()):
            for c in range(self.table.columnCount()):
                item = self.table.item(r, c)
                if item:
                    if r == row:
                        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
                    else:
                        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                        
        self.table.editItem(self.table.item(row, 1))

    def action_cancel(self):
        self.set_fields_locked(True)
        self.load_data()

    def load_data(self):
        last_code = self.search_code.text() if hasattr(self, 'search_code') and self.search_code else ""
        last_name = self.search_name.text() if hasattr(self, 'search_name') and self.search_name else ""
        last_extra = self.search_extra.text() if hasattr(self, 'search_extra') and self.search_extra else ""

        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(0)
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            extra_query = f", {self.col_extra}" if self.col_extra else ""
            cursor.execute(f"SELECT {self.col_code}, {self.col_name}{extra_query} FROM {self.table_name}")
            rows = cursor.fetchall()
            
            self.table.setRowCount(len(rows))
            
            for i, row in enumerate(rows):
                self.table.setItem(i, 0, QTableWidgetItem(str(row[0] if row[0] is not None else "")))
                self.table.setItem(i, 1, QTableWidgetItem(str(row[1] if row[1] is not None else "")))
                if self.col_extra and len(row) > 2:
                    self.table.setItem(i, 2, QTableWidgetItem(str(row[2] if row[2] is not None else "")))
            
            conn.close()
            
            if last_code or last_name or last_extra:
                self.filter_data()
            self.update_search_geometries()
                
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))
        self.table.setUpdatesEnabled(True)

    def filter_data(self):
        s_code = self.search_code.text().lower() if hasattr(self, 'search_code') and self.search_code else ""
        s_name = self.search_name.text().lower() if hasattr(self, 'search_name') and self.search_name else ""
        s_extra = self.search_extra.text().lower() if hasattr(self, 'search_extra') and self.search_extra else ""
        
        for r in range(self.table.rowCount()): 
            item_c = self.table.item(r, 0)
            item_n = self.table.item(r, 1)
            item_e = self.table.item(r, 2) if self.col_extra else None
            
            txt_c = item_c.text().lower() if item_c else ""
            txt_n = item_n.text().lower() if item_n else ""
            txt_e = item_e.text().lower() if item_e else ""
            
            if s_code in txt_c and s_name in txt_n and (not self.col_extra or s_extra in txt_e):
                self.table.setRowHidden(r, False)
            else:
                self.table.setRowHidden(r, True)

    def save_changes(self):
        if not (self.check_permission("Add") or self.check_permission("Edit")):
            QMessageBox.critical(self, "Access Denied", f"You don't have permission to Save data in {self.windowTitle()}.")
            return
        
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            
            for r in range(self.table.rowCount()):
                item_code = self.table.item(r, 0)
                item_name = self.table.item(r, 1)
                item_extra = self.table.item(r, 2) if self.col_extra else None
                
                code = item_code.text().strip() if item_code else ""
                name = item_name.text().strip() if item_name else ""
                extra = item_extra.text().strip() if item_extra else ""
                
                if not code: continue
                
                cursor.execute(f"SELECT COUNT(*) FROM {self.table_name} WHERE {self.col_code} = %s", (code,))
                exists = cursor.fetchone()[0] > 0
                
                if exists:
                    if self.col_extra:
                        cursor.execute(f"UPDATE {self.table_name} SET {self.col_name} = %s, {self.col_extra} = %s WHERE {self.col_code} = %s", (name, extra, code))
                    else:
                        cursor.execute(f"UPDATE {self.table_name} SET {self.col_name} = %s WHERE {self.col_code} = %s", (name, code))
                else:
                    if self.col_extra:
                        cursor.execute(f"INSERT INTO {self.table_name} ({self.col_code}, {self.col_name}, {self.col_extra}) VALUES (%s, %s, %s)", (code, name, extra))
                    else:
                        cursor.execute(f"INSERT INTO {self.table_name} ({self.col_code}, {self.col_name}) VALUES (%s, %s)", (code, name))
            
            conn.commit()
            conn.close()
            QMessageBox.information(self, "Success", "Data Saved Successfully!")
            self.set_fields_locked(True)
            self.load_data() 
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))

    def delete_record(self):
        if not self.check_permission("Delete"):
            QMessageBox.critical(self, "Access Denied", f"You don't have permission to Delete data in {self.windowTitle()}.")
            return
        row = self.table.currentRow()
        if row >= 0: 
            item_code = self.table.item(row, 0)
            code = item_code.text().strip() if item_code else ""
            if not code:
                return
            
            if QMessageBox.question(self, "Confirm Delete", "Are you sure you want to delete this record permanently?") != QMessageBox.StandardButton.Yes:
                return

            try:
                conn = self.controller.get_db_connection()
                cursor = conn.cursor()
                cursor.execute(f"DELETE FROM {self.table_name} WHERE {self.col_code} = %s", (code,))
                conn.commit()
                conn.close()
                self.load_data()
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))
        else:
            QMessageBox.warning(self, "Select Record", "Please select a valid record to delete.")

class ModelGroupMasterDialog(MasterDialogBase):
    def __init__(self, controller, parent=None):
        super().__init__(controller, "Model Group Master", "ModelGroups", "GroupCode", "GroupName", "Group Code", "Group Name", parent)

class ColorMasterDialog(MasterDialogBase):
    def __init__(self, controller, parent=None):
        super().__init__(controller, "Color Master", "Colors", "ColorID", "ColorName", "Color ID", "Color Name", parent)

class FinanceMasterDialog(MasterDialogBase):
    def __init__(self, controller, parent=None):
        super().__init__(controller, "Finance Master", "Finance", "FinanceCode", "FinanceName", "Finance Code", "Finance Name", parent)
        self.table.setColumnHidden(0, True)
        self.update_search_geometries()

    def save_changes(self):
        if not (self.check_permission("Add") or self.check_permission("Edit")):
            QMessageBox.critical(self, "Access Denied", f"You don't have permission to Save data in {self.windowTitle()}.")
            return
        
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            
            cursor.execute(f"SELECT {self.col_code} FROM {self.table_name}")
            existing_codes = [row[0] for row in cursor.fetchall() if row[0] and str(row[0]).startswith("FIN")]
            max_id = 0
            for c in existing_codes:
                try:
                    num = int(c[3:])
                    if num > max_id: max_id = num
                except: pass
            
            for r in range(self.table.rowCount()):
                item_code = self.table.item(r, 0)
                item_name = self.table.item(r, 1)
                
                code = item_code.text().strip() if item_code else ""
                name = item_name.text().strip() if item_name else ""
                
                if not name: continue
                
                if not code:
                    max_id += 1
                    new_code = f"FIN{max_id:03d}"
                    cursor.execute(f"INSERT INTO {self.table_name} ({self.col_code}, {self.col_name}) VALUES (%s, %s)", (new_code, name))
                    self.table.setItem(r, 0, QTableWidgetItem(new_code))
                else:
                    cursor.execute(f"UPDATE {self.table_name} SET {self.col_name} = %s WHERE {self.col_code} = %s", (name, code))
            
            conn.commit()
            conn.close()
            QMessageBox.information(self, "Success", "Data Saved Successfully!")
            self.set_fields_locked(True)
            self.load_data()
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))

class EmployeeMasterDialog(MasterDialogBase):
    def __init__(self, controller, parent=None):
        super().__init__(controller, "Employee Master", "Employees", "EmployeeID", "EmployeeName", "Employee ID", "Employee Name", parent, col_extra="Designation", lbl_extra="Designation")

class HMSISchemeMasterDialog(MasterDialogBase):
    def __init__(self, controller, parent=None):
        super().__init__(controller, "HMSI Scheme", "HMSISchemes", "SchemeCode", "SchemeName", "Scheme Code", "Scheme Name", parent)
        self.table.setColumnHidden(0, True)
        self.resize(500, 400)
        self.update_search_geometries()

    def save_changes(self):
        if not (self.check_permission("Add") or self.check_permission("Edit")):
            QMessageBox.critical(self, "Access Denied", f"You don't have permission to Save data in {self.windowTitle()}.")
            return
        
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            
            cursor.execute(f"SELECT {self.col_code} FROM {self.table_name}")
            existing_codes = [row[0] for row in cursor.fetchall() if row[0] and str(row[0]).startswith("SCH")]
            max_id = 0
            for c in existing_codes:
                try:
                    num = int(c[3:])
                    if num > max_id: max_id = num
                except: pass
            
            for r in range(self.table.rowCount()):
                item_code = self.table.item(r, 0)
                item_name = self.table.item(r, 1)
                
                code = item_code.text().strip() if item_code else ""
                name = item_name.text().strip() if item_name else ""
                
                if not name: continue
                
                if not code:
                    max_id += 1
                    new_code = f"SCH{max_id:03d}"
                    cursor.execute(f"INSERT INTO {self.table_name} ({self.col_code}, {self.col_name}) VALUES (%s, %s)", (new_code, name))
                    self.table.setItem(r, 0, QTableWidgetItem(new_code))
                else:
                    cursor.execute(f"UPDATE {self.table_name} SET {self.col_name} = %s WHERE {self.col_code} = %s", (name, code))
            
            conn.commit()
            conn.close()
            QMessageBox.information(self, "Success", "Data Saved Successfully!")
            self.set_fields_locked(True)
            self.load_data()
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))

class ModelMasterDialog(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("Model Master")
        self.resize(800, 450)
        self.setStyleSheet("background-color: #f0f0f0; font-family: 'Segoe UI', sans-serif;")
        
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(10)
        
        header_layout = QHBoxLayout()
        lbl_title = QLabel("Model Master Entry")
        lbl_title.setStyleSheet("font-size: 22px; font-weight: bold; color: #333;")
        header_layout.addWidget(lbl_title)
        header_layout.addStretch()
        
        self.btn_search = QPushButton("Search / List")
        self.btn_search.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogListView))
        self.btn_search.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_search.setStyleSheet("""
            QPushButton { background-color: #0078d7; color: white; padding: 5px 12px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #a0cfee; color: #ffffff; }
        """)
        self.btn_search.clicked.connect(self.open_list)
        header_layout.addWidget(self.btn_search)
        
        main_layout.addLayout(header_layout)
        
        group = QGroupBox("Vehicle Details")
        group.setStyleSheet("""
            QGroupBox { background-color: white; border: 1px solid #ccc; border-radius: 4px; margin-top: 10px; font-weight: bold; color: #333; }
            QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; padding: 0 5px; left: 10px; }
            QLabel { background-color: transparent; font-weight: bold; font-size: 13px; color: #2c3e50; border: none; }
            QLineEdit, QComboBox { padding: 4px; border: 1px solid #ccc; border-radius: 3px; background-color: #fff; color: #333; }
            QLineEdit:focus, QComboBox:focus { border: 1px solid #0078d7; }
            QLineEdit:read-only, QComboBox:disabled { background-color: #e0e0e0; color: #333; }
            QComboBox QAbstractItemView { background-color: #ffffff; color: #333333; selection-background-color: #bbdefb; selection-color: #000000; }
            QComboBox QAbstractItemView::item:hover, QComboBox QAbstractItemView::item:selected { background-color: #bbdefb; color: #000000; }
        """)
        
        form_layout = QGridLayout(group)
        form_layout.setContentsMargins(15, 20, 15, 15)
        form_layout.setSpacing(10)
        
        self.entries = {}
        fields = [
            ("Model No", "ModelNo", "text"), ("Model Code", "ModelCode", "text"),
            ("Model Category", "ModelCategory", "combo"), ("Model Name", "ModelName", "text"),
            ("Model Variant", "ModelVariant", "text"), ("Type", "TypeName", "combo"),
            ("Color Name", "ColorName", "combo"), ("MTOC", "MTOC", "text"),
            ("Description Name", "DescriptionName", "text"), ("Model Group", "HSNNo", "combo")
        ]
        
        for i, (label, key, ftype) in enumerate(fields):
            row = i // 2
            col = (i % 2) * 2
            
            lbl = QLabel(label + ":")
            lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            
            if ftype == "combo":
                ent = QComboBox()
                ent.setEditable(False)
                ent.setItemDelegate(QStyledItemDelegate())
                ent.setMaxVisibleItems(5)
                ent.setMaxVisibleItems(3)
                ent.view().setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                ent.setStyleSheet("""
                    QComboBox { combobox-popup: 0; padding: 4px; border: 1px solid #ccc; border-radius: 3px; background-color: #fff; color: #333; }
                    QComboBox:focus { border: 1px solid #0078d7; }
                    QComboBox:disabled { background-color: #e0e0e0; color: #333; }
                    QComboBox QAbstractItemView { 
                        background-color: white; color: #2c3e50; 
                        selection-background-color: #3498db; selection-color: white; 
                        border: 1px solid #bdc3c7; border-radius: 4px; outline: none; 
                    }
                    QComboBox QAbstractItemView::item { padding: 6px 10px; }
                    QComboBox QAbstractItemView QScrollBar:vertical { 
                        width: 10px; background: #ecf0f1; margin: 0px; border-radius: 4px;
                    }
                    QComboBox QAbstractItemView QScrollBar::handle:vertical { 
                        background: #95a5a6; border-radius: 4px; min-height: 20px;
                    }
                    QComboBox QAbstractItemView QScrollBar::handle:vertical:hover { background: #7f8c8d; }
                    QComboBox QAbstractItemView QScrollBar::add-line:vertical, 
                    QComboBox QAbstractItemView QScrollBar::sub-line:vertical { 
                        width: 0px; height: 0px; border: none; background: none; 
                    }
                    QComboBox QAbstractItemView QScrollBar::up-arrow:vertical, QComboBox QAbstractItemView QScrollBar::down-arrow:vertical { 
                        background: none; width: 0px; height: 0px; border: none; 
                    }
                    QComboBox QAbstractItemView QScrollBar::add-page:vertical, 
                    QComboBox QAbstractItemView QScrollBar::sub-page:vertical { 
                        background: none; border: none; 
                    }
                """)
            else:
                ent = QLineEdit()
            
            self.entries[key] = ent
            
            form_layout.addWidget(lbl, row, col)
            form_layout.addWidget(ent, row, col+1)

        main_layout.addWidget(group)
        
        QTimer.singleShot(50, self.load_combos)

        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)
        
        self.btn_add = QPushButton("➕ Add")
        self.btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add.setStyleSheet("""
            QPushButton { background-color: #3498db; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #a0cfee; color: #ffffff; }
        """)
        self.btn_add.clicked.connect(self.action_add)

        self.btn_edit = QPushButton("✏ Edit")
        self.btn_edit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_edit.setStyleSheet("""
            QPushButton { background-color: #f39c12; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #fadcb3; color: #ffffff; }
        """)
        self.btn_edit.clicked.connect(self.action_edit)

        self.btn_save = QPushButton("💾 Save")
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.setStyleSheet("""
            QPushButton { background-color: #27ae60; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #a8dcb9; color: #ffffff; }
        """)
        self.btn_save.clicked.connect(self.save_data)
        
        self.btn_clear = QPushButton("↩ Clear")
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear.setStyleSheet("""
            QPushButton { background-color: #95a5a6; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #d5dbdb; color: #ffffff; }
        """)
        self.btn_clear.clicked.connect(self.clear_form)

        self.btn_delete = QPushButton("❌ Delete")
        self.btn_delete.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_delete.setStyleSheet("""
            QPushButton { background-color: #e74c3c; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #f5b7b1; color: #ffffff; }
        """)
        self.btn_delete.clicked.connect(self.delete_data)

        self.btn_exit = QPushButton("🚪 Exit")
        self.btn_exit.setShortcut("Esc")
        self.btn_exit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_exit.setStyleSheet("QPushButton { background-color: #7f8c8d; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }")
        self.btn_exit.clicked.connect(self.close)
        
        btn_layout.addWidget(self.btn_add)
        btn_layout.addWidget(self.btn_edit)
        btn_layout.addWidget(self.btn_save)
        btn_layout.addWidget(self.btn_clear)
        btn_layout.addWidget(self.btn_delete)
        btn_layout.addWidget(self.btn_exit)
        
        main_layout.addLayout(btn_layout)
        
        self.is_edit = False
        self.entries["ModelNo"].setReadOnly(True)
        self.entries["ModelNo"].setPlaceholderText("Auto-Generated")
        self.set_fields_locked(True)

    def load_combos(self):
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            
            self.entries["ModelCategory"].addItems(["EV", "MC", "SC"])
            self.entries["ModelCategory"].setCurrentIndex(-1)
            
            cursor.execute("SELECT ColorID, ColorName FROM Colors")
            self.entries["ColorName"].addItems([f"{r[0]} - {r[1]}" for r in cursor.fetchall()])
            self.entries["ColorName"].setCurrentIndex(-1)
            
            try:
                self.entries["TypeName"].addItems(["ID", "2ID", "3ID", "4ID", "5ID", "6ID", "7ID", "8ID"])
                cursor.execute("SELECT DISTINCT TypeName FROM ModelMaster")
                self.entries["TypeName"].addItems([r[0] for r in cursor.fetchall() if r[0]])
                self.entries["TypeName"].setCurrentIndex(-1)
            except: pass
            
            cursor.execute("SELECT GroupCode, GroupName FROM ModelGroups")
            self.entries["HSNNo"].addItems([f"{r[0]} - {r[1]}" for r in cursor.fetchall()])
            self.entries["HSNNo"].setCurrentIndex(-1)
            
            conn.close()
        except: pass

    def set_fields_locked(self, locked):
        for k, e in self.entries.items():
            if k == "ModelNo": continue
            if isinstance(e, QComboBox):
                e.setEnabled(not locked)
            else:
                e.setReadOnly(locked)
                
        self.btn_save.setEnabled(not locked)
        self.btn_clear.setEnabled(not locked)
        self.btn_add.setEnabled(locked)
        self.btn_edit.setEnabled(locked)
        self.btn_delete.setEnabled(locked)
        self.btn_search.setEnabled(locked)

    def action_add(self):
        if not self.controller.has_permission("Model Master", "Add"):
            QMessageBox.critical(self, "Access Denied", "You don't have permission to Add data in Model Master.")
            return
        self.is_edit = False
        self.clear_form()
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT MAX(CAST(ModelNo AS UNSIGNED)) FROM ModelMaster")
            row = cursor.fetchone()
            max_id = row[0] if row and row[0] is not None else 0
            new_id = str(max_id + 1)
            self.entries["ModelNo"].setText(new_id)
            conn.close()
            self.set_fields_locked(False)
            self.entries["ModelCode"].setFocus()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Error generating Model No: {e}")

    def action_edit(self):
        if not self.controller.has_permission("Model Master", "Edit"):
            QMessageBox.critical(self, "Access Denied", "You don't have permission to Edit data in Model Master.")
            return
        if not self.entries["ModelNo"].text():
            QMessageBox.warning(self, "Warning", "Please select a record to edit first.")
            return
        self.set_fields_locked(False)
        self.is_edit = True

    def clear_form(self):
        self.is_edit = False
        for k, e in self.entries.items():
            if isinstance(e, QComboBox):
                e.setCurrentIndex(-1)
                e.setCurrentText("")
            else:
                e.clear()
        self.set_fields_locked(True)
        self.entries["ModelNo"].setPlaceholderText("Auto-Generated")

    def save_data(self):
        if not (self.controller.has_permission("Model Master", "Add") or self.controller.has_permission("Model Master", "Edit")):
            QMessageBox.critical(self, "Access Denied", "You don't have permission to Save data in Model Master.")
            return
        
        data = {}
        for k, v in self.entries.items():
            if isinstance(v, QComboBox):
                data[k] = v.currentText().strip()
            else:
                data[k] = v.text().strip()
                
        if not data["ModelNo"]:
            QMessageBox.warning(self, "Error", "Model No is missing. Click 'Add' to generate one.")
            return
        if not data["MTOC"]:
            QMessageBox.warning(self, "Error", "MTOC is required.")
            return
        if not data["ModelCode"] or not data["ModelName"]:
            QMessageBox.warning(self, "Error", "Model Code and Model Name are also required.")
            return

        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            
            if self.is_edit:
                cursor.execute("UPDATE ModelMaster SET ModelCode=%s, ModelName=%s, ModelVariant=%s, TypeName=%s, ColorName=%s, ModelCategory=%s, MTOC=%s, DescriptionName=%s, HSNNo=%s WHERE ModelNo=%s",
                               (data["ModelCode"], data["ModelName"], data["ModelVariant"], data["TypeName"], data["ColorName"], data["ModelCategory"], data["MTOC"], data["DescriptionName"], data["HSNNo"], data["ModelNo"]))
            else:
                cursor.execute("INSERT INTO ModelMaster (ModelNo, ModelCode, ModelName, ModelVariant, TypeName, ColorName, ModelCategory, MTOC, DescriptionName, HSNNo) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                               (data["ModelNo"], data["ModelCode"], data["ModelName"], data["ModelVariant"], data["TypeName"], data["ColorName"], data["ModelCategory"], data["MTOC"], data["DescriptionName"], data["HSNNo"]))
            
            conn.commit()
            conn.close()
            QMessageBox.information(self, "Success", "Data Saved.")
            self.clear_form()
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))

    def delete_data(self):
        if not self.controller.has_permission("Model Master", "Delete"):
            QMessageBox.critical(self, "Access Denied", "You don't have permission to Delete data in Model Master.")
            return
            
        m_no = self.entries["ModelNo"].text().strip()
        if not m_no: return
        
        if QMessageBox.question(self, "Confirm Delete", "Are you sure you want to delete this Model permanently?") != QMessageBox.StandardButton.Yes:
            return

        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("DELETE FROM ModelMaster WHERE ModelNo=%s", (m_no,))
            conn.commit()
            conn.close()
            QMessageBox.information(self, "Success", "Deleted.")
            self.clear_form()
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))

    def open_list(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Select Vehicle Model")
        dlg.resize(850, 450)
        dlg.setStyleSheet("background-color: #f4f6f9; font-family: 'Segoe UI', sans-serif;")
        
        l = QVBoxLayout(dlg)
        l.setContentsMargins(15, 15, 15, 15)
        l.setSpacing(10)
        
        search_layout = QGridLayout()
        search_layout.setSpacing(10)
        
        lbl_field = QLabel("Search On Field :")
        lbl_field.setStyleSheet("font-weight: bold; color: #2c3e50; font-size: 13px;")
        
        cb_search_field = QComboBox()
        cb_search_field.setItemDelegate(QStyledItemDelegate())
        cb_search_field.setStyleSheet("""
            QComboBox { padding: 6px; border: 1px solid #bdc3c7; border-radius: 3px; background-color: #fff; color: #333; font-size: 13px; }
            QComboBox QAbstractItemView { background-color: #fff; color: #333; selection-background-color: #bbdefb; selection-color: #000; border: 1px solid #bdc3c7; }
        """)
        cb_search_field.setMinimumWidth(350)
        col_headers = ["Model No", "Model Code", "Model Name", "Model Variant", "Type Name", "Color Name", "Model Category", "MTOC", "Description Name", "Model Group"]
        cb_search_field.addItems(col_headers)
        
        lbl_text = QLabel("Search Text :")
        lbl_text.setStyleSheet("font-weight: bold; color: #2c3e50; font-size: 13px;")
        
        le_search_text = QLineEdit()
        le_search_text.setPlaceholderText("Type to search...")
        le_search_text.setStyleSheet("QLineEdit { padding: 6px; border: 1px solid #bdc3c7; border-radius: 3px; background-color: #fff; color: #333; font-size: 13px; }")
        le_search_text.setMinimumWidth(350)
        
        btn_do_search = QPushButton("🔍 Search")
        btn_do_search.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_do_search.setStyleSheet("""
            QPushButton { background-color: #2980b9; color: white; padding: 6px 15px; border-radius: 3px; font-weight: bold; font-size: 13px; }
            QPushButton:hover { background-color: #3498db; }
        """)
        
        search_layout.addWidget(lbl_field, 0, 0)
        search_layout.addWidget(cb_search_field, 0, 1)
        search_layout.addWidget(lbl_text, 1, 0)
        search_layout.addWidget(le_search_text, 1, 1)
        search_layout.addWidget(btn_do_search, 1, 2)
        search_layout.setColumnStretch(3, 1)
        
        l.addLayout(search_layout)

        t = QTableWidget()
        t.setColumnCount(10)
        t.setHorizontalHeaderLabels(col_headers)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setAlternatingRowColors(True)
        t.verticalHeader().setVisible(False)
        t.setStyleSheet("""
            QTableWidget { background-color: white; border: 1px solid #bdc3c7; border-radius: 4px; font-size: 13px; gridline-color: #ecf0f1; outline: none; }
            QHeaderView::section { background-color: #2c3e50; color: white; padding: 10px 8px; font-weight: bold; border: none; border-right: 1px solid #34495e; border-bottom: 2px solid #2980b9; }
            QTableWidget::item { padding: 6px 10px; }
            QTableWidget::item:selected { background-color: #3498db; color: white; font-weight: bold; }
        """)
        t.horizontalHeader().setStretchLastSection(True)
        l.addWidget(t)
        
        conn = self.controller.get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT ModelNo, ModelCode, ModelName, ModelVariant, TypeName, ColorName, ModelCategory, MTOC, DescriptionName, HSNNo FROM ModelMaster")
        rows = cursor.fetchall()
        t.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for j, val in enumerate(r):
                t.setItem(i, j, QTableWidgetItem(str(val)))
        t.resizeColumnsToContents()
        conn.close()
        
        def select():
            row = t.currentRow()
            if row >= 0:
                self.is_edit = True
                keys = ["ModelNo", "ModelCode", "ModelName", "ModelVariant", "TypeName", "ColorName", "ModelCategory", "MTOC", "DescriptionName", "HSNNo"]
                for j, k in enumerate(keys):
                    val = t.item(row, j).text()
                    widget = self.entries[k]
                    if isinstance(widget, QComboBox):
                        widget.setCurrentText(val)
                    else:
                        widget.setText(val)
                self.set_fields_locked(True)
                dlg.accept()
        
        t.doubleClicked.connect(select)
        
        def filter_table():
            search_col = cb_search_field.currentIndex()
            search_txt = le_search_text.text().lower()
            
            for r in range(t.rowCount()):
                item = t.item(r, search_col)
                if item and search_txt in item.text().lower():
                    t.setRowHidden(r, False)
                else:
                    t.setRowHidden(r, True)
                    
        le_search_text.textChanged.connect(filter_table)
        cb_search_field.currentIndexChanged.connect(filter_table)
        btn_do_search.clicked.connect(filter_table)
        
        dlg.activateWindow()
        dlg.raise_()
        le_search_text.setFocus()
        
        dlg.exec()

class BranchSelectionDialog(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("Select Branch")
        self.resize(800, 450)
        self.setStyleSheet("background-color: #f4f6f9; font-family: 'Segoe UI', sans-serif;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        lbl_title = QLabel("Select Branch")
        lbl_title.setStyleSheet("font-size: 22px; font-weight: bold; color: #333;")
        layout.addWidget(lbl_title)
        
        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["Branch Code", "Branch Name", "Position", "Dealer Name"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setStyleSheet("""
            QTableWidget { background-color: white; border: 1px solid #bdc3c7; border-radius: 4px; }
            QHeaderView::section { background-color: #34495e; color: white; padding: 8px; font-weight: bold; }
            QTableWidget::item { padding: 5px; }
            QTableWidget::item:selected { background-color: #3498db; color: white; }
        """)
        layout.addWidget(self.table)
        
        # Branch Management Buttons
        btn_manage_layout = QHBoxLayout()
        self.btn_add = QPushButton("➕ Add")
        self.btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add.setStyleSheet("QPushButton { background-color: #3498db; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; } QPushButton:disabled { background-color: #a0cfee; }")
        self.btn_add.clicked.connect(self.action_add)

        self.btn_edit = QPushButton("✏ Edit")
        self.btn_edit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_edit.setStyleSheet("QPushButton { background-color: #f39c12; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; } QPushButton:disabled { background-color: #fadcb3; }")
        self.btn_edit.clicked.connect(self.action_edit)

        self.btn_save = QPushButton("💾 Save")
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.setStyleSheet("QPushButton { background-color: #27ae60; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; } QPushButton:disabled { background-color: #a8dcb9; }")
        self.btn_save.clicked.connect(self.save_changes)
        
        self.btn_delete = QPushButton("❌ Delete")
        self.btn_delete.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_delete.setStyleSheet("QPushButton { background-color: #c0392b; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; } QPushButton:disabled { background-color: #d98880; }")
        self.btn_delete.clicked.connect(self.action_delete)
        
        btn_manage_layout.addWidget(self.btn_add)
        btn_manage_layout.addWidget(self.btn_edit)
        btn_manage_layout.addWidget(self.btn_save)
        btn_manage_layout.addWidget(self.btn_delete)
        btn_manage_layout.addStretch()
        layout.addLayout(btn_manage_layout)
        
        QTimer.singleShot(50, self.load_data)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        btn_select = QPushButton("✔ Select")
        btn_select.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_select.setStyleSheet("QPushButton { background-color: #27ae60; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }")
        btn_select.clicked.connect(self.select_branch)
        btn_layout.addWidget(btn_select)

        btn_cancel = QPushButton("↩ Cancel")
        btn_cancel.setShortcut("Esc")
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.setStyleSheet("QPushButton { background-color: #e74c3c; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }")
        btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(btn_cancel)
        btn_layout.addStretch()
        
        layout.addLayout(btn_layout)
        self.set_fields_locked(True)

        # Hide manage buttons if the user does not have the respective permissions
        if not self.check_permission("Add"):
            self.btn_add.setVisible(False)
        if not self.check_permission("Edit"):
            self.btn_edit.setVisible(False)
        if not self.check_permission("Save"):
            self.btn_save.setVisible(False)
        if not self.check_permission("Delete"):
            self.btn_delete.setVisible(False)

    def set_fields_locked(self, locked):
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers if locked else QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed)
        self.btn_save.setEnabled(not locked)
        self.btn_add.setEnabled(locked)
        self.btn_edit.setEnabled(locked)
        self.btn_delete.setEnabled(locked)

    def check_permission(self, permission):
        if self.controller.username in ["Dhaval", "admin"]:
            return True
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM UserRights WHERE UserID=%s AND Module='Select Branch' AND Permission=%s", (self.controller.username, permission))
            res = cursor.fetchone()[0] > 0
            conn.close()
            return res
        except:
            return False

    def action_add(self):
        if not self.check_permission("Add"):
            QMessageBox.critical(self, "Access Denied", "You don't have permission to add branches.")
            return
        self.set_fields_locked(False)
        row = self.table.rowCount()
        self.table.insertRow(row)
        for c in range(4):
            self.table.setItem(row, c, QTableWidgetItem(""))
        self.table.scrollToBottom()
        self.table.setCurrentCell(row, 0)

    def action_edit(self):
        if not self.check_permission("Edit"):
            QMessageBox.critical(self, "Access Denied", "You don't have permission to edit branches.")
            return
        if self.table.currentRow() < 0:
            QMessageBox.warning(self, "Action Required", "Please select a branch to edit.")
            return
        self.set_fields_locked(False)

    def save_changes(self):
        if not self.check_permission("Save"):
            QMessageBox.critical(self, "Access Denied", "You don't have permission to save branches.")
            return
            
        # आखिरी टाइप किए गए बॉक्स का डेटा सुरक्षित करने के लिए फोकस हटाना
        self.table.setCurrentCell(-1, -1)
        self.table.clearFocus()
        
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            for r in range(self.table.rowCount()):
                code = self.table.item(r, 0).text().strip() if self.table.item(r, 0) else ""
                name = self.table.item(r, 1).text().strip() if self.table.item(r, 1) else ""
                pos = self.table.item(r, 2).text().strip() if self.table.item(r, 2) else ""
                dealer = self.table.item(r, 3).text().strip() if self.table.item(r, 3) else ""
                
                if not code or not name: continue
                
                cursor.execute("SELECT BranchCode FROM Branches WHERE BranchCode=%s", (code,))
                if cursor.fetchone():
                    cursor.execute("UPDATE Branches SET BranchName=%s, Position=%s, DealerName=%s WHERE BranchCode=%s", (name, pos, dealer, code))
                else:
                    cursor.execute("INSERT INTO Branches (BranchCode, BranchName, Position, DealerName) VALUES (%s, %s, %s, %s)", (code, name, pos, dealer))
            conn.commit()
            conn.close()
            QMessageBox.information(self, "Success", "Branches saved successfully!")
            self.set_fields_locked(True)
            self.load_data()
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))

    def action_delete(self):
        if not self.check_permission("Delete"):
            QMessageBox.critical(self, "Access Denied", "You don't have permission to delete branches.")
            return
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Action Required", "Please select a branch to delete.")
            return
        
        code = self.table.item(row, 0).text().strip() if self.table.item(row, 0) else ""
        if not code:
            self.table.removeRow(row)
            return
            
        if QMessageBox.question(self, "Confirm Delete", f"Are you sure you want to delete branch '{code}' permanently?") == QMessageBox.StandardButton.Yes:
            try:
                conn = self.controller.get_db_connection()
                cursor = conn.cursor()
                cursor.execute("DELETE FROM Branches WHERE BranchCode=%s", (code,))
                conn.commit()
                conn.close()
                QMessageBox.information(self, "Success", "Branch deleted successfully!")
                self.load_data()
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))

    def load_data(self):
        self.table.setUpdatesEnabled(False) 
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT BranchCode, BranchName, Position, DealerName FROM Branches ORDER BY OrderIndex ASC")
            rows = cursor.fetchall()
            self.table.setRowCount(len(rows))
            for i, r in enumerate(rows):
                for j, val in enumerate(r):                    
                    self.table.setItem(i, j, QTableWidgetItem(str(val)))
            
            self.table.resizeColumnsToContents()
            self.table.resizeRowsToContents()
            
            header = self.table.horizontalHeader()
            header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
            header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
            header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
            header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
            header.setStretchLastSection(True)
            
            total_height = header.height() + 25 # Scrollbar ke liye jagah taki font na kate
            for r in range(self.table.rowCount()):
                total_height += self.table.rowHeight(r)
            self.table.setMaximumHeight(total_height) # Vertical white space ko hatane ke liye
            
            conn.close()
        except: pass
        self.table.setUpdatesEnabled(True)

    def select_branch(self):
        row = self.table.currentRow()
        if row >= 0:
            self.controller.current_branch = {
                "code": self.table.item(row, 0).text(),
                "name": self.table.item(row, 1).text()
            }
            self.controller.branch_updated.emit(self.controller.current_branch['name'], self.controller.current_branch['code'])
            self.controller.status_updated.emit(f"Selected Branch: {self.controller.current_branch['name']} ({self.controller.current_branch['code']})")
            self.accept()
        else:
            QMessageBox.warning(self, "Warning", "Select a row.")

class HiRiseIdsDialog(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("HI-RISE Credentials Manager")
        self.setWindowIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_VistaShield))
        self.resize(500, 600)
        self.setStyleSheet("""
            QDialog {
                background-color: #f4f6f9;
                font-family: 'Segoe UI', sans-serif;
            }
            QGroupBox {
                background-color: white;
                border: 1px solid #d1d8e0;
                border-radius: 8px;
                margin-top: 10px;
                font-weight: bold;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                padding: 0 10px;
                left: 10px;
            }
            QLabel {
                font-size: 14px;
                color: #2c3e50;
            }
            QLineEdit, QComboBox {
                padding: 8px;
                font-size: 14px;
                border: 1px solid #bdc3c7;
                border-radius: 4px;
                background-color: white;
                color: #1e293b;
            }
            QLineEdit:focus, QComboBox:focus {
                border: 1.5px solid #3498db;
                background-color: #f8fafc;
            }
            QLineEdit:read-only, QComboBox:disabled {
                background-color: #e2e8f0;
                color: #64748b;
            }
            QTableWidget {
                background-color: white;
                border: 1px solid #bdc3c7;
                border-radius: 4px;
                font-size: 13px;
            }
            QHeaderView::section {
                background-color: #2980b9;
                color: white;
                padding: 8px;
                font-weight: bold;
                border: none;
            }
            QPushButton {
                background-color: #e6e6e6;
                border: 1px solid #a6a6a6;
                padding: 8px 15px;
                border-radius: 4px;
                font-weight: bold;
                color: #333;
                font-size: 13px;
            }
            QPushButton:hover {
                background-color: #dcdcdc;
            }
        """)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(15)

        lbl_title = QLabel("Manage HiRise Login Accounts")
        lbl_title.setStyleSheet("font-size: 20px; font-weight: bold; color: #2980b9;")
        lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main_layout.addWidget(lbl_title)

        group = QGroupBox("Account Details")
        form_layout = QGridLayout(group)
        form_layout.setContentsMargins(15, 25, 15, 15)
        form_layout.setVerticalSpacing(15)
        form_layout.setHorizontalSpacing(10)

        form_layout.addWidget(QLabel("👤 Select User ID:"), 0, 0)
        self.e_uid = QComboBox()
        self.e_uid.setEditable(True)
        self.e_uid.setItemDelegate(QStyledItemDelegate())
        self.e_uid.setPlaceholderText("Select or Enter User ID")
        self.e_uid.currentIndexChanged.connect(self.on_user_selected)
        form_layout.addWidget(self.e_uid, 0, 1)

        form_layout.addWidget(QLabel("🔑 Password:"), 1, 0)
        
        pass_layout = QHBoxLayout()
        pass_layout.setContentsMargins(0,0,0,0)
        pass_layout.setSpacing(0)
        self.e_pwd = QLineEdit()
        self.e_pwd.setPlaceholderText("Enter HiRise Password")
        self.e_pwd.setEchoMode(QLineEdit.EchoMode.Password)
        pass_layout.addWidget(self.e_pwd)
        
        self.btn_show_pass = QPushButton("👁️")
        self.btn_show_pass.setCheckable(True)
        self.btn_show_pass.setToolTip("Show/Hide Password")
        self.btn_show_pass.setFixedWidth(40)
        self.btn_show_pass.setStyleSheet("QPushButton { border: 1px solid #bdc3c7; border-left: none; background-color: #f0f0f0; border-top-right-radius: 4px; border-bottom-right-radius: 4px; font-size: 16px; }")
        self.btn_show_pass.clicked.connect(self.toggle_password_visibility)
        pass_layout.addWidget(self.btn_show_pass)
        
        form_layout.addLayout(pass_layout, 1, 1)

        form_layout.addWidget(QLabel("🔒 OTP:"), 2, 0)
        self.e_otp = QLineEdit()
        self.e_otp.setPlaceholderText("OTP (if required)")
        form_layout.addWidget(self.e_otp, 2, 1)

        form_layout.addWidget(QLabel("🏢 Branch Code:"), 3, 0)
        self.e_bcode = QLineEdit()
        form_layout.addWidget(self.e_bcode, 3, 1)

        form_layout.addWidget(QLabel("🏢 Branch Name:"), 4, 0)
        self.e_bname = QLineEdit()
        form_layout.addWidget(self.e_bname, 4, 1)

        form_layout.addWidget(QLabel("📍 Position:"), 5, 0)
        self.e_pos = QLineEdit()
        form_layout.addWidget(self.e_pos, 5, 1)

        form_layout.addWidget(QLabel("🤝 Dealer Name:"), 6, 0)
        self.e_dealer = QLineEdit()
        form_layout.addWidget(self.e_dealer, 6, 1)

        lbl_note = QLabel("The first saved account is used as default for auto-login.")
        lbl_note.setStyleSheet("font-size: 11px; color: #7f8c8d; font-style: italic;")
        form_layout.addWidget(lbl_note, 7, 1)
        
        form_layout.setRowStretch(8, 1) 

        main_layout.addWidget(group)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.btn_login = QPushButton("🚀 Login")
        self.btn_login.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_login.setStyleSheet("""
            QPushButton { background-color: #2980b9; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #9cb4c4; color: white; }
        """)
        self.btn_login.clicked.connect(self.action_login)
        btn_layout.addWidget(self.btn_login)

        self.btn_add = QPushButton("➕ Add")
        self.btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add.setStyleSheet("""
            QPushButton { background-color: #3498db; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #a0cfee; color: #ffffff; }
        """)
        self.btn_add.clicked.connect(self.action_add)
        
        self.btn_edit = QPushButton("✏ Edit")
        self.btn_edit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_edit.setStyleSheet("""
            QPushButton { background-color: #f39c12; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #fadcb3; color: #ffffff; }
        """)
        self.btn_edit.clicked.connect(self.action_edit)
        
        self.btn_save = QPushButton("💾 Save")
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.setStyleSheet("""
            QPushButton { background-color: #27ae60; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #a8dcb9; color: #ffffff; }
        """)
        self.btn_save.clicked.connect(self.action_save)

        self.btn_delete = QPushButton("❌ Delete")
        self.btn_delete.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_delete.setStyleSheet("""
            QPushButton { background-color: #c0392b; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #d98880; color: #ffffff; }
        """)
        self.btn_delete.clicked.connect(self.action_delete)

        self.btn_exit = QPushButton("🚪 Exit")
        self.btn_exit.setShortcut("Esc")
        self.btn_exit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_exit.setStyleSheet("""
            QPushButton { background-color: #7f8c8d; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #bdc3c7; color: #ffffff; }
        """)
        self.btn_exit.clicked.connect(self.close)

        btn_layout.addWidget(self.btn_add)
        btn_layout.addWidget(self.btn_edit)
        btn_layout.addWidget(self.btn_save)
        btn_layout.addWidget(self.btn_delete)
        btn_layout.addWidget(self.btn_exit)
        btn_layout.addStretch()

        main_layout.addLayout(btn_layout)

        self.current_db_id = None
        self.user_data_list = [] 
        self.load_data()
        self.set_fields_locked(True)
        self.e_uid.setEnabled(True)

    def set_fields_locked(self, locked):
        self.e_pwd.setReadOnly(locked)
        self.e_otp.setReadOnly(locked)
        self.e_bcode.setReadOnly(locked)
        self.e_bname.setReadOnly(locked)
        self.e_pos.setReadOnly(locked)
        self.e_dealer.setReadOnly(locked)
        
        self.btn_show_pass.setEnabled(True) # यह पासवर्ड शो बटन को हमेशा चालू रखेगा

        self.btn_save.setEnabled(not locked)
        self.btn_add.setEnabled(locked)
        self.btn_edit.setEnabled(locked)
        self.btn_delete.setEnabled(locked)
        self.btn_login.setEnabled(locked)
        self.btn_exit.setEnabled(locked)

    def eventFilter(self, source, event):
        return super().eventFilter(source, event)

    def toggle_password_visibility(self, checked):
        if checked:
            self.e_pwd.setEchoMode(QLineEdit.EchoMode.Normal)
            self.btn_show_pass.setText("🙈")
        else:
            self.e_pwd.setEchoMode(QLineEdit.EchoMode.Password)
            self.btn_show_pass.setText("👁️")

    def load_data(self):
        self.e_uid.blockSignals(True)
        self.e_uid.clear()
        self.clear_form()
        self.user_data_list = []
        
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT id, hirise_user, hirise_pass, hirise_otp, BranchCode, BranchName, Position, DealerName FROM HiRiseCredentials ORDER BY hirise_user")
            rows = cursor.fetchall()
            conn.close()
            
            for row in rows:
                data = {
                    'id': str(row[0]),
                    'user': str(row[1]),
                    'pass': str(row[2]),
                    'otp': str(row[3]),
                    'bcode': str(row[4]) if row[4] else "",
                    'bname': str(row[5]) if row[5] else "",
                    'pos': str(row[6]) if row[6] else "",
                    'dealer': str(row[7]) if row[7] else ""
                }
                self.user_data_list.append(data)
                self.e_uid.addItem(data['user'])
                
        except Exception as e:
            show_error_message(self, e)
        
        self.e_uid.setCurrentIndex(-1)
        self.e_uid.blockSignals(False)
        self.set_fields_locked(True)
        self.e_uid.setEnabled(True)

    def on_user_selected(self):
        idx = self.e_uid.currentIndex()
        if idx >= 0 and idx < len(self.user_data_list):
            self.set_fields_locked(True)
            self.e_uid.setEnabled(True)
            data = self.user_data_list[idx]
            self.current_db_id = data['id']
            self.e_pwd.setText(data['pass'])
            self.e_otp.setText(data['otp'])
            self.e_bcode.setText(data['bcode'])
            self.e_bname.setText(data['bname'])
            self.e_pos.setText(data['pos'])
            self.e_dealer.setText(data['dealer'])
        else:
            pass

    def action_add(self):
        self.clear_form()
        self.e_uid.setCurrentIndex(-1)
        self.set_fields_locked(False)
        self.e_uid.setEnabled(True)
        self.e_uid.setFocus()
        
    def action_edit(self):
        if not self.e_uid.currentText().strip():
            QMessageBox.warning(self, "Action Required", "Please select an account to edit first.")
            return
        self.set_fields_locked(False)
        self.e_uid.setEnabled(True) # UID combo box को अनलॉक करना ताकि उसे बदला जा सके
        self.e_uid.setFocus()

    def clear_form(self):
        self.current_db_id = None
        self.e_uid.setCurrentText("")
        self.e_pwd.clear()
        self.e_otp.clear()
        self.e_bcode.clear()
        self.e_bname.clear()
        self.e_pos.clear()
        self.e_dealer.clear()

    def action_save(self):
        uid = self.e_uid.currentText().strip()
        pwd = self.e_pwd.text().strip()
        otp = self.e_otp.text().strip()
        bcode = self.e_bcode.text().strip()
        bname = self.e_bname.text().strip()
        pos = self.e_pos.text().strip()
        dealer = self.e_dealer.text().strip()
        
        if not uid or not pwd:
            QMessageBox.warning(self, "Validation", "User ID and Password are required.")
            return

        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            
            if not self.current_db_id:
                 for data in self.user_data_list:
                     if data['user'].lower() == uid.lower():
                         self.current_db_id = data['id']
                         break
            
            if self.current_db_id:
                cursor.execute("UPDATE HiRiseCredentials SET hirise_user=%s, hirise_pass=%s, hirise_otp=%s, BranchCode=%s, BranchName=%s, Position=%s, DealerName=%s WHERE id=%s", 
                               (uid, pwd, otp, bcode, bname, pos, dealer, self.current_db_id))
            else:
                cursor.execute("SELECT MAX(id) FROM HiRiseCredentials")
                row = cursor.fetchone()
                max_id = row[0] if row and row[0] else 0
                new_id = max_id + 1
                
                cursor.execute("INSERT INTO HiRiseCredentials (id, hirise_user, hirise_pass, hirise_otp, BranchCode, BranchName, Position, DealerName) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                               (new_id, uid, pwd, otp, bcode, bname, pos, dealer))
            
            conn.commit()
            conn.close()
            QMessageBox.information(self, "Success", "Saved Successfully!")
            self.load_data()
            idx = self.e_uid.findText(uid)
            if idx >= 0:
                self.e_uid.setCurrentIndex(idx)
            self.set_fields_locked(True)
            self.e_uid.setEnabled(True)
        except Exception as e:
            show_error_message(self, e)

    def action_login(self):
        uid = self.e_uid.currentText().strip()
        pwd = self.e_pwd.text().strip()
        otp = self.e_otp.text().strip()
        
        if not uid or not pwd:
            QMessageBox.warning(self, "Validation", "User ID and Password are required to login.")
            return
            
        self.controller.start_login_thread(uid, pwd, otp)
        self.accept()

    def action_delete(self):
        if not self.current_db_id:
            QMessageBox.warning(self, "Select", "Please select an account to delete.")
            return
        
        if QMessageBox.question(self, "Confirm", "Delete this account?") == QMessageBox.StandardButton.Yes:
            try:
                conn = self.controller.get_db_connection()
                cursor = conn.cursor()
                cursor.execute("DELETE FROM HiRiseCredentials WHERE id=%s", (self.current_db_id,))
                conn.commit()
                conn.close()
                self.load_data()
            except Exception as e:
                show_error_message(self, e)

class VehicleStockWindow(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("Vehicle Stock Availability")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMaximizeButtonHint | Qt.WindowType.WindowMinimizeButtonHint)
        self.resize(1100, 700)
        self.setWindowState(Qt.WindowState.WindowMaximized)
        self.setStyleSheet("background-color: #f4f6f9; font-family: 'Segoe UI', sans-serif;")
        
        layout = QVBoxLayout(self)
        
        # Header
        h_layout = QHBoxLayout()
        lbl = QLabel("Vehicle Stock Availability")
        lbl.setStyleSheet("font-size: 18px; font-weight: bold; color: #2c3e50;")
        h_layout.addWidget(lbl)
        
        # Left Stretch (To center buttons)
        h_layout.addStretch()
        
        # --- Filter Options ---
        self.rb_unbooked = QRadioButton("UnBooked Only")
        self.rb_both = QRadioButton("Both : Booked/UnBooked")
        self.rb_both.setChecked(True) # Default Select Both
        
        self.rb_unbooked.setStyleSheet("font-weight: bold; margin-right: 5px; color: #2c3e50;")
        self.rb_both.setStyleSheet("font-weight: bold; margin-right: 10px; color: #2c3e50;")
        h_layout.addWidget(self.rb_unbooked)
        h_layout.addWidget(self.rb_both)
        
        btn_ok = QPushButton("OK")
        btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ok.setStyleSheet("background-color: #34495e; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold;")
        btn_ok.clicked.connect(self.load_data)
        h_layout.addWidget(btn_ok)

        btn_cancel = QPushButton("Cancel")
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.setStyleSheet("background-color: #e74c3c; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold;")
        btn_cancel.clicked.connect(self.reset_filters)
        h_layout.addWidget(btn_cancel)

        h_layout.addSpacing(15)
        
        btn_upload = QPushButton("📂 Upload Stock")
        btn_upload.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_upload.setStyleSheet("background-color: #e67e22; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold;")
        btn_upload.clicked.connect(self.upload_stock_data)
        h_layout.addWidget(btn_upload)

        btn_save = QPushButton("💾 Save Changes")
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.setStyleSheet("background-color: #2980b9; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold;")
        btn_save.clicked.connect(self.save_changes)
        h_layout.addWidget(btn_save)

        btn_delete = QPushButton("❌ Delete Selected")
        btn_delete.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_delete.setStyleSheet("background-color: #c0392b; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold;")
        btn_delete.clicked.connect(self.delete_selected)
        h_layout.addWidget(btn_delete)

        btn_refresh = QPushButton("🔄 Refresh Data")
        btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_refresh.setStyleSheet("background-color: #27ae60; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold;")
        btn_refresh.clicked.connect(self.load_data)
        h_layout.addWidget(btn_refresh)

        btn_exit = QPushButton("🚪 Exit")
        btn_exit.setShortcut("Esc")
        btn_exit.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_exit.setStyleSheet("background-color: #7f8c8d; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold;")
        btn_exit.clicked.connect(self.close)
        h_layout.addWidget(btn_exit)

        # Right Stretch (To center buttons)
        h_layout.addStretch()
        
        layout.addLayout(h_layout)
        
        # Permanent Headers (Excel connection removed)
        self.headers = [
            "Select", 
            "Customer Name","Model Category","Model Code","Model Name", "Model Variant","Frame Number", 
            "Engine No/Motor No","Color","Color Code","Type","Description Name","Product Name (MTOC)", 
            "Transfer Order No", "Order Status", "Order Type", "Date Of Order Placement", "Process Shipment Date",
            "Inventory Location", "Network Name", "Network Code", "Network Type", "Key No",
            "Battery No","Booking Reference","EX-Showroom Price","Physical Status","Vehicle Status", "Transferred By"
        ]

        # --- Single Table with Search Row ---
        self.table = QTableWidget()
        self.table.setColumnCount(len(self.headers))
        self.table.setHorizontalHeaderLabels(self.headers)
        self.table.horizontalHeader().setVisible(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet("QTableWidget { background-color: white; border: 1px solid #bdc3c7; } QHeaderView::section { background-color: #34495e; color: white; padding: 8px; font-weight: bold; }")
        
        # --- Header Search Setup ---
        # Initialize Header
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        
        # Install Event Filter to handle resizing/scrolling updates for search boxes
        header.installEventFilter(self)
        self.table.horizontalScrollBar().valueChanged.connect(self.update_search_geometries)
        header.sectionResized.connect(self.update_search_geometries)
        
        self.header_widgets = {} # Store search widgets
        
        layout.addWidget(self.table)

        QTimer.singleShot(100, self.load_data)

    def eventFilter(self, source, event):
        # Keep search widgets aligned when header resizes or paints
        if source == self.table.horizontalHeader() and event.type() == QEvent.Type.Resize:
            self.update_search_geometries()
        return super().eventFilter(source, event)

    def update_search_geometries(self):
        # Update position of search widgets to match column headers
        header = self.table.horizontalHeader()
        for col, widget in self.header_widgets.items():
            # Get column position and width
            x = header.sectionViewportPosition(col)
            w = header.sectionSize(col)
            h = header.height()
            
            # Position widget at the bottom of the header item
            widget_h = 25
            widget_y = h - widget_h - 4 # 4px padding from bottom
            
            # Set Geometry (Add slight padding inside)
            if isinstance(widget, QCheckBox):
                # Align checkbox to Left
                chk_width = 22 # Width of the white box
                # Ensure it doesn't exceed column width
                if w > chk_width:
                    offset = 4 # Left padding
                    widget.setGeometry(x + offset, widget_y, chk_width, widget_h)
                else:
                    widget.setGeometry(x, widget_y, w, widget_h)
            else:
                widget.setGeometry(x + 2, widget_y, w - 4, widget_h)
            
            # Show/Hide based on column visibility (if scrolled out of view logic handled by Qt usually, but safer here)
            if w <= 0: # Column hidden
                widget.hide()
            else:
                widget.show()
                widget.raise_() # Ensure widget stays on top of header painting

    def reset_filters(self):
        self.rb_both.setChecked(True)
        self.load_data()

    def upload_stock_data(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "Select Stock File", "", "Excel Files (*.xlsx *.xls)")
        if not file_path:
            return
            
        try:
            import pandas as pd
            df = pd.read_excel(file_path).fillna("")
            
            # --- VALIDATION: Check against Model Master (MTOC) ---
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            
            # Fetch valid combinations AND details (Type, Description) from Model Master
            cursor.execute("SELECT MTOC, ModelName, ModelVariant, TypeName, DescriptionName FROM ModelMaster")
            master_data = {}
            for r in cursor.fetchall():
                if r[0]:
                    # Key: (MTOC, ModelName, ModelVariant) -> Value: (TypeName, DescriptionName)
                    k = (str(r[0]).strip().upper(), str(r[1]).strip().upper(), str(r[2]).strip().upper())
                    master_data[k] = (str(r[3]).strip(), str(r[4]).strip())
            
            # Fetch Color Master Data to replace Color names dynamically
            cursor.execute("SELECT ColorID, ColorName FROM Colors")
            color_master = {}
            for r in cursor.fetchall():
                if r[0]:
                    color_master[str(r[0]).strip().upper()] = str(r[1]).strip()
            
            valid_combos = set(master_data.keys())
            
            mtoc_col = "Product Name (MTOC)"
            model_col = "Model Name"
            variant_col = "Model Variant"
            
            missing_cols = []
            if mtoc_col not in df.columns: missing_cols.append(mtoc_col)
            if model_col not in df.columns: missing_cols.append(model_col)
            if variant_col not in df.columns: missing_cols.append(variant_col)
            
            if missing_cols:
                QMessageBox.critical(self, "Error", f"Excel does not contain required columns: {', '.join(missing_cols)}")
                conn.close()
                return

            valid_rows = []
            skipped_count = 0
            
            for _, row in df.iterrows():
                excel_mtoc = str(row[mtoc_col]).strip().upper()
                excel_model = str(row[model_col]).strip().upper()
                excel_variant = str(row[variant_col]).strip().upper()
                
                if (excel_mtoc, excel_model, excel_variant) in valid_combos:
                    valid_rows.append(row)
                else:
                    skipped_count += 1
            
            if not valid_rows:
                QMessageBox.warning(self, "Validation Failed", "No records matched with Model Master.\n(Check MTOC, Model Name, and Variant).")
                conn.close()
                return

            msg = f"Ready to upload {len(valid_rows)} valid records."
            if skipped_count > 0:
                msg += f"\n\n⚠️ {skipped_count} records will be SKIPPED (Mismatch in MTOC/Model/Variant)."
            msg += "\n\nPrevious stock data will be CLEARED. Proceed?"
            
            reply = QMessageBox.question(self, "Confirm Upload", msg, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if reply != QMessageBox.StandardButton.Yes:
                conn.close()
                return
            
            # Clear existing data
            cursor.execute("DELETE FROM VehicleStock")
            
            # Detect Engine Number column from Excel headers (Handle variations)
            engine_excel_col = "Engine No/Motor No" # Default
            # Map lowercase headers to actual headers
            header_map = {str(col).strip().lower(): str(col).strip() for col in df.columns}
            possible_engine_headers = ["engine no/motor no", "engine no", "engine number", "motor no", "motor number", "engine no."]
            for cand in possible_engine_headers:
                if cand in header_map:
                    engine_excel_col = header_map[cand]
                    break
            
            # Mapping Excel Headers to DB Columns
            # Map format: DB_Column -> Excel_Header_in_File
            col_map = {
                "CustomerName": "Customer Name", "ModelCategory": "Model Category", "ModelCode": "Model Code",
                "ModelName": "Model Name", "ModelVariant": "Model Variant", "FrameNo": "Frame Number",
                "EngineNo": engine_excel_col, "Color": "Color", "ColorCode": "Color Code",
                "TypeName": "Type", "DescriptionName": "Description Name", "MTOC": "Product Name (MTOC)",
                "TransferOrderNo": "Transfer Order No", "OrderStatus": "Order Status", "OrderType": "Order Type",
                "DateOfOrderPlacement": "Date Of Order Placement", "ProcessShipmentDate": "Process Shipment Date",
                "InventoryLocation": "Inventory Location",
                "NetworkName": "Network Name", "NetworkCode": "Network Code", "NetworkType": "Network Type",
                "KeyNo": "Key No", "BatteryNo": "Battery No", "BookingRef": "Booking Reference",
                "ExShowroomPrice": "EX-Showroom Price", "PhysicalStatus": "Physical Status", "VehicleStatus": "Vehicle Status"
            }
            
            data_to_insert = []
            for row in valid_rows:
                # Fetch Type & Description from Master Data based on match
                k_mtoc = str(row[mtoc_col]).strip().upper()
                k_model = str(row[model_col]).strip().upper()
                k_variant = str(row[variant_col]).strip().upper()
                key = (k_mtoc, k_model, k_variant)
                
                m_type, m_desc = master_data.get(key, ("", ""))
                
                # Get matched Color from Color Master based on Color Code
                excel_color_code = str(row["Color Code"]).strip().upper() if "Color Code" in row else ""
                fallback_color = str(row["Color"]).strip() if "Color" in row else ""
                m_color_name = color_master.get(excel_color_code, fallback_color)
                
                record = []
                for db_col, excel_col in col_map.items():
                    # Auto-fill Type and Description from Model Master
                    if db_col == "TypeName":
                        val = m_type
                    elif db_col == "DescriptionName":
                        val = m_desc
                    elif db_col == "Color":
                        val = m_color_name
                    else:
                        # Find value in Excel, else empty string
                        val = str(row[excel_col]).strip() if excel_col in row else ""
                    
                    record.append(val)
                data_to_insert.append(tuple(record))
            
            query = "INSERT INTO VehicleStock (CustomerName, ModelCategory, ModelCode, ModelName, ModelVariant, FrameNo, EngineNo, Color, ColorCode, TypeName, DescriptionName, MTOC, TransferOrderNo, OrderStatus, OrderType, DateOfOrderPlacement, ProcessShipmentDate, InventoryLocation, NetworkName, NetworkCode, NetworkType, KeyNo, BatteryNo, BookingRef, ExShowroomPrice, PhysicalStatus, VehicleStatus) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
            
            cursor.executemany(query, data_to_insert)
            conn.commit()
            conn.close()
            
            QMessageBox.information(self, "Success", f"Successfully uploaded {len(data_to_insert)} records!\n(Skipped: {skipped_count})")
            self.load_data()
            
        except Exception as e:
            show_error_message(self, f"Upload Failed:\n{e}")

    def save_changes(self):
        reply = QMessageBox.question(self, "Confirm Save", "Are you sure you want to save changes to the database?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            
            # DB Columns mapping (Order matches table columns)
            db_cols = ["CustomerName", "ModelCategory", "ModelCode", "ModelName", "ModelVariant", 
                       "FrameNo", "EngineNo", "Color", "ColorCode", "TypeName", "DescriptionName", "MTOC",
                       "TransferOrderNo", "OrderStatus", "OrderType", "DateOfOrderPlacement",
                       "ProcessShipmentDate", "InventoryLocation", "NetworkName", "NetworkCode", "NetworkType", 
                       "KeyNo", "BatteryNo", "BookingRef", "ExShowroomPrice", "PhysicalStatus", "VehicleStatus", "TransferredBy"]
            
            for row in range(0, self.table.rowCount()): # Start from 0 (Row 0 is now Data)
                data = []
                # Skip column 0 (Select Checkbox)
                for col in range(1, self.table.columnCount()):
                    item = self.table.item(row, col)
                    data.append(item.text().strip() if item else "")
                
                frame_no = data[5] # Index 5 is Frame Number (Used as Key)
                if not frame_no: continue
                
                set_clauses = []
                values = []
                for i, col_name in enumerate(db_cols):
                    set_clauses.append(f"{col_name}=%s")
                    values.append(data[i])
                
                values.append(frame_no) # For WHERE clause
                
                sql = f"UPDATE VehicleStock SET {', '.join(set_clauses)} WHERE FrameNo=%s"
                cursor.execute(sql, values)
                
            conn.commit()
            conn.close()
            QMessageBox.information(self, "Success", "Changes saved successfully!")
            
        except Exception as e:
            show_error_message(self, f"Save Failed:\n{e}")

    def delete_selected(self):
        rows = []
        for row in range(0, self.table.rowCount()): # Start from 0
            # Check if row is visible (filtered)
            if not self.table.isRowHidden(row):
                item = self.table.item(row, 0)
                if item and item.checkState() == Qt.CheckState.Checked:
                    rows.append(row)
        
        rows.sort(reverse=True)
            
        if not rows:
            QMessageBox.warning(self, "Select Rows", "Please check/tick rows to delete.")
            return
            
        if QMessageBox.question(self, "Confirm Delete", f"Delete {len(rows)} selected record(s)?") != QMessageBox.StandardButton.Yes:
            return
            
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            
            frame_nos = []
            engine_nos = []
            for row in rows:
                frame_no = self.table.item(row, 6).text().strip() if self.table.item(row, 6) else ""
                engine_no = self.table.item(row, 7).text().strip() if self.table.item(row, 7) else ""
                
                if frame_no:
                    frame_nos.append(frame_no)
                elif engine_no:
                    engine_nos.append(engine_no)
            
            # Chunked deletion for Frame Numbers (500 at a time to prevent packet overflow)
            if frame_nos:
                chunk_size = 500
                for i in range(0, len(frame_nos), chunk_size):
                    chunk = frame_nos[i:i+chunk_size]
                    placeholders = ', '.join(['%s'] * len(chunk))
                    cursor.execute(f"DELETE FROM VehicleStock WHERE FrameNo IN ({placeholders})", tuple(chunk))
                    
            # Fallback: Delete by Engine Number if Frame Number is empty
            if engine_nos:
                chunk_size = 500
                for i in range(0, len(engine_nos), chunk_size):
                    chunk = engine_nos[i:i+chunk_size]
                    placeholders = ', '.join(['%s'] * len(chunk))
                    cursor.execute(f"DELETE FROM VehicleStock WHERE EngineNo IN ({placeholders})", tuple(chunk))
            
            conn.commit()
            conn.close()
            
            for row in rows:
                self.table.removeRow(row)
                
            QMessageBox.information(self, "Success", "Selected records deleted.")
            self.setWindowTitle(f"Vehicle Stock Availability - Total Records: {self.table.rowCount()}")
            
        except Exception as e:
            show_error_message(self, f"Delete Failed:\n{e}")

    def load_data(self):
        self.table.setRowCount(0)
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            
            where_clause = ""
            if hasattr(self, 'rb_unbooked') and self.rb_unbooked.isChecked():
                where_clause = " WHERE BookingRef IS NULL OR BookingRef = ''"
            
            query = f"""
                SELECT CustomerName, ModelCategory, ModelCode, ModelName, ModelVariant, FrameNo, 
                       EngineNo, Color, ColorCode, TypeName, DescriptionName, MTOC,
                       TransferOrderNo, OrderStatus, OrderType, DateOfOrderPlacement, 
                       ProcessShipmentDate, InventoryLocation, NetworkName, NetworkCode, NetworkType, 
                       KeyNo, BatteryNo, BookingRef, ExShowroomPrice, PhysicalStatus, VehicleStatus, TransferredBy 
                FROM VehicleStock{where_clause}
            """
            cursor.execute(query)
            rows = cursor.fetchall()
            conn.close()
            
            # Reset Table (Only Data Rows)
            self.table.setRowCount(len(rows))
            
            # --- Setup Header Widgets (Search Boxes) ---
            # Clean up old widgets if any
            for w in self.header_widgets.values():
                w.deleteLater()
            self.header_widgets = {}
            
            header = self.table.horizontalHeader()
            header.setFixedHeight(60) # Increase header height to fit text + search box
            
            # 1. Select All Checkbox (Col 0)
            self.chk_all = QCheckBox(header)
            # White background for visibility on dark header, centered box
            self.chk_all.setStyleSheet("QCheckBox { background-color: white; border: 1px solid #bdc3c7; border-radius: 2px; margin-left:4px; }")
            self.chk_all.stateChanged.connect(self.toggle_select_all)
            self.chk_all.setToolTip("Select All")
            self.chk_all.show()
            self.header_widgets[0] = self.chk_all
            
            # 2. Search Inputs (Col 1+)
            for col in range(1, self.table.columnCount()):
                filter_input = QLineEdit()
                filter_input.setParent(header) # Add to Header
                filter_input.setPlaceholderText("Search...")
                filter_input.setStyleSheet("background-color: white; border: 1px solid #bdc3c7; font-size: 11px; padding: 1px; border-radius: 2px; color: black;")
                filter_input.textChanged.connect(self.filter_data)
                filter_input.show()
                self.header_widgets[col] = filter_input
            
            # Initial positioning
            self.update_search_geometries()
            
            for i, row in enumerate(rows):
                r_idx = i
                
                # Checkbox for Row
                self.table.setItem(r_idx, 0, QTableWidgetItem(""))
                self.table.item(r_idx, 0).setCheckState(Qt.CheckState.Unchecked)
                
                for j, val in enumerate(row):
                    self.table.setItem(r_idx, j + 1, QTableWidgetItem(str(val) if val else ""))
            
            self.table.resizeColumnsToContents()
            
            self.table.setColumnWidth(0, 50) # Fixed width for Select column

            self.setWindowTitle(f"Vehicle Stock Availability - Total Records: {len(rows)}")
            
        except Exception as e:
            QMessageBox.warning(self, "Database Error", f"Could not load data:\n{str(e)}")

    def toggle_select_all(self, state):
        # State 2 = Checked, 0 = Unchecked
        check_state = Qt.CheckState.Checked if state == 2 else Qt.CheckState.Unchecked
        
        for row in range(0, self.table.rowCount()): # Start from 0
            # Only select visible rows (respects filter)
            if not self.table.isRowHidden(row):
                item = self.table.item(row, 0)
                if item:
                    item.setCheckState(check_state)

    def filter_data(self):
        search_terms = {}
        # Skip Col 0 (Select)
        for col in range(1, self.table.columnCount()):
            widget = self.header_widgets.get(col)
            if widget and widget.text().strip():
                search_terms[col] = widget.text().lower().strip()
        
        visible_count = 0
        for row in range(0, self.table.rowCount()): # Start from 0
            visible = True
            for col, term in search_terms.items():
                item = self.table.item(row, col)
                text = item.text().lower() if item else ""
                if term not in text:
                    visible = False
                    break
            self.table.setRowHidden(row, not visible)
            if visible:
                visible_count += 1
        
        self.setWindowTitle(f"Vehicle Stock Availability - Total Records: {visible_count}")


# ==========================================
# FULLY DYNAMIC SYSTEM SECURITY DIALOG CODE
# ==========================================
class SystemSecurityDialog(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("System Security - Advanced User Rights")
        self.resize(850, 650)
        self.setStyleSheet("background-color: #f4f6f9; font-family: 'Segoe UI', sans-serif;")
        
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(15)
        
        # --- Title & User Selection ---
        header_layout = QHBoxLayout()
        lbl_title = QLabel("🛡️ Dynamic User Rights Management")
        lbl_title.setStyleSheet("font-size: 22px; font-weight: bold; color: #2c3e50;")
        header_layout.addWidget(lbl_title)
        header_layout.addStretch()
        
        lbl_user = QLabel("Select User:")
        lbl_user.setStyleSheet("font-weight: bold; font-size: 14px;")
        header_layout.addWidget(lbl_user)
        
        self.combo_users = QComboBox()
        self.combo_users.setItemDelegate(QStyledItemDelegate())
        self.combo_users.setStyleSheet("""
            QComboBox { padding: 6px; border: 1px solid #bdc3c7; border-radius: 4px; min-width: 150px; font-size: 14px; background-color: white; color: black; }
            QComboBox QAbstractItemView { background-color: white; color: black; selection-background-color: #bbdefb; selection-color: black; outline: 0px; border: 1px solid #ccc; }
            QComboBox QAbstractItemView::item { padding: 5px; min-height: 25px; }
            QComboBox QAbstractItemView::item:selected, QComboBox QAbstractItemView::item:hover { background-color: #bbdefb; color: black; }
        """)
        self.load_users()
        self.combo_users.currentIndexChanged.connect(self.load_user_rights)
        header_layout.addWidget(self.combo_users)
        
        main_layout.addLayout(header_layout)
        
        # --- Dynamic Rights Structure Get Karna ---
        self.rights_dict = self.get_dynamic_rights()

        # --- Scroll Area setup ---
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setStyleSheet("QScrollArea { border: none; background-color: transparent; }")
        
        container_widget = QWidget()
        container_layout = QVBoxLayout(container_widget)
        
        self.checkboxes = {} 

        # Auto-generate UI based on dictionary
        for category, modules in self.rights_dict.items():
            group = QGroupBox(category)
            group.setStyleSheet("""
                QGroupBox { 
                    font-weight: bold; font-size: 15px; color: #2980b9; 
                    border: 1px solid #bdc3c7; border-radius: 6px; 
                    margin-top: 25px; background-color: white;
                }
                QGroupBox::title { 
                    subcontrol-origin: margin; subcontrol-position: top left; left: 15px; 
                    padding: 0 5px; background-color: white;
                }
            """)
            g_layout = QGridLayout(group)
            g_layout.setContentsMargins(15, 25, 15, 15)
            g_layout.setVerticalSpacing(15)
            
            row = 0
            for mod_name, perms in modules.items():
                lbl = QLabel(mod_name)
                lbl.setStyleSheet("font-weight: bold; color: #34495e; font-size: 13px; min-width: 160px;")
                g_layout.addWidget(lbl, row, 0)
                
                chk_layout = QHBoxLayout()
                chk_layout.setSpacing(15)
                chk_layout.setContentsMargins(0, 0, 0, 0)
                self.checkboxes[mod_name] = {}
                
                for perm in perms:
                    chk = QCheckBox(perm)
                    chk.setStyleSheet("""
                        QCheckBox { color: #2c3e50; font-size: 13px; }
                        QCheckBox:disabled { color: #95a5a6; }
                    """)
                    self.checkboxes[mod_name][perm] = chk
                    chk_layout.addWidget(chk)
                    
                chk_layout.addStretch() 
                
                chk_container = QWidget()
                chk_container.setLayout(chk_layout)
                
                g_layout.addWidget(chk_container, row, 1)
                g_layout.setColumnStretch(1, 1) 
                
                row += 1
                
            container_layout.addWidget(group)
            
        container_layout.addStretch()
        scroll_area.setWidget(container_widget)
        main_layout.addWidget(scroll_area)
        
        # --- Buttons ---
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        
        self.btn_edit = QPushButton("✏ Edit")
        self.btn_edit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_edit.setStyleSheet("""
            QPushButton { background-color: #f39c12; color: white; padding: 10px 25px; border-radius: 4px; font-weight: bold; font-size: 14px; }
            QPushButton:disabled { background-color: #fadcb3; color: #ffffff; }
        """)
        self.btn_edit.clicked.connect(self.enable_editing)
        btn_layout.addWidget(self.btn_edit)
        
        self.btn_save = QPushButton("💾 Save Rights")
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.setStyleSheet("""
            QPushButton { background-color: #27ae60; color: white; padding: 10px 25px; border-radius: 4px; font-weight: bold; font-size: 14px; }
            QPushButton:disabled { background-color: #a8dcb9; color: #ffffff; }
        """)
        self.btn_save.clicked.connect(self.save_rights)
        btn_layout.addWidget(self.btn_save)
        
        btn_cancel = QPushButton("↩ Close")
        btn_cancel.setShortcut("Esc")
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.setStyleSheet("background-color: #c0392b; color: white; padding: 10px 25px; border-radius: 4px; font-weight: bold; font-size: 14px;")
        btn_cancel.clicked.connect(self.close)
        btn_layout.addWidget(btn_cancel)
        
        main_layout.addLayout(btn_layout)
        
        self.set_read_only(True)

    def get_dynamic_rights(self):
        """
        Yeh function database se dynamically branches nikalega aur options banayega.
        Future me koi naya option add karna ho, to bas is dictionary me ek line add karni hai.
        """
        branches = []
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT BranchName FROM Branches ORDER BY OrderIndex ASC")
            # Database se sabhi branch names fetch kar liye
            branches = [row[0] for row in cursor.fetchall() if row[0]]
            conn.close()
        except Exception as e:
            print(f"Could not load branches dynamically: {e}")
            branches = ["Main Branch"] # Fallback agar DB connect na ho
            
        # Dynamically creating rights array based on Database Branches
        stock_transfer_rights = ["Access Module"] + [f"Transfer to {b}" for b in branches]
        invoice_rights = ["Allow Access"] + [f"Invoice from {b}" for b in branches]

        return {
            "🛠️ MASTERS": {
                "Model Group Master": ["View", "Add", "Edit", "Delete"],
                "Color Master":       ["View", "Add", "Edit", "Delete"],
                "Finance Master":     ["View", "Add", "Edit", "Delete"],
                "Employee Master":    ["View", "Add", "Edit", "Delete"],
                "Model Master":       ["View", "Add", "Edit", "Delete"],
                "Select Branch":      ["Add", "Edit", "Save", "Delete"],
                "HMSI Scheme":        ["View", "Add", "Edit", "Delete"]
                # FUTURE UPDATE: Naya master yaha add karein -> "New XYZ Master": ["View", "Add", "Edit", "Delete"]
            },
            "🔄 TRANSACTIONS & SALES": {
                "Create Enquiry":     ["Allow Access"],
                "Create Invoice":     invoice_rights, # Auto-fetched from DB
                "Stock Transfer":     stock_transfer_rights # Auto-fetched from DB
            },
            "📊 STOCK & REPORTS": {
                "Vehicle Stock":      ["View Stock", "Upload Stock Excel", "Modify/Save Changes", "Delete Records"]
            },
            "⚙️ UTILITIES": {
                "HI-RISE Credentials": ["Manage Credentials"],
                "System Security":     ["Manage User Rights"],
                "Dealer Alerts":       ["Post Alert", "Delete Alert"]
            }
        }

    def load_users(self):
        self.combo_users.clear()
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT UserID FROM Users")
            users = [row[0] for row in cursor.fetchall()]
            conn.close()
            self.combo_users.addItems(users)
        except Exception as e:
            print(f"Error loading users: {e}")

    def load_user_rights(self):
        # Jab user change ho to sabhi checkboxes reset kar do
        for mod_name, perms in self.checkboxes.items():
            for key, chk in perms.items():
                chk.setChecked(False)
                
        selected_user = self.combo_users.currentText()
        if selected_user:
            try:
                conn = self.controller.get_db_connection()
                cursor = conn.cursor()
                cursor.execute("SELECT Module, Permission FROM UserRights WHERE UserID = %s", (selected_user,))
                rows = cursor.fetchall()
                conn.close()
                
                for row in rows:
                    if row[0] in self.checkboxes and row[1] in self.checkboxes[row[0]]:
                        self.checkboxes[row[0]][row[1]].setChecked(True)
            except Exception as e:
                print(f"Error loading rights: {e}")
                
        self.set_read_only(True)

    def set_read_only(self, locked):
        for mod_name, perms in self.checkboxes.items():
            for perm_name, chk in perms.items():
                chk.setEnabled(not locked)
        self.btn_save.setEnabled(not locked)
        self.btn_edit.setEnabled(locked)

    def enable_editing(self):
        self.set_read_only(False)

    def save_rights(self):
        selected_user = self.combo_users.currentText()
        if not selected_user:
            QMessageBox.warning(self, "Error", "Please select a user first.")
            return

        rights_data = []
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            
            # Pehle purane rights clear karenge
            cursor.execute("DELETE FROM UserRights WHERE UserID = %s", (selected_user,))
            
            for mod_name, perms in self.checkboxes.items():
                mod_rights = []
                for perm_name, chk in perms.items():
                    if chk.isChecked():
                        mod_rights.append(perm_name)
                        # Naye rights DB me insert honge
                        cursor.execute("INSERT INTO UserRights (UserID, Module, Permission) VALUES (%s, %s, %s)", (selected_user, mod_name, perm_name))
                
                if mod_rights: 
                    rights_data.append(f"{mod_name} -> {', '.join(mod_rights)}")
                    
            conn.commit()
            conn.close()
        except Exception as e:
            QMessageBox.critical(self, "Database Error", f"Could not save rights:\n{e}")
            return

        result_str = "\n".join(rights_data)
        if not result_str:
            result_str = "No rights assigned."

        QMessageBox.information(self, "Rights Saved", f"Rights successfully updated for '{selected_user}'!")
        self.accept()


class StockTransferredReportWindow(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("Stock Transferred Report")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMaximizeButtonHint | Qt.WindowType.WindowMinimizeButtonHint)
        self.setMinimumSize(600, 400)
        self.resize(1200, 700)
        self.setWindowState(Qt.WindowState.WindowMaximized)
        self.setStyleSheet("background-color: #f4f6f9; font-family: 'Segoe UI', sans-serif;")
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(15)
        
        # --- Header Row 1: Filters ---
        h_layout1 = QHBoxLayout()
        
        lbl_title = QLabel("📊 Stock Transferred Report")
        lbl_title.setStyleSheet("font-size: 20px; font-weight: bold; color: #2c3e50;")
        h_layout1.addWidget(lbl_title)
        
        h_layout1.addStretch()
        
        # Filters
        lbl_branch = QLabel("Branch (Network):")
        lbl_branch.setStyleSheet("font-weight: bold; font-size: 13px;")
        self.cb_branch = QComboBox()
        self.cb_branch.setItemDelegate(QStyledItemDelegate())
        self.cb_branch.setStyleSheet("""
            QComboBox { padding: 5px; border: 1px solid #bdc3c7; border-radius: 3px; min-width: 150px; background-color: white; color: black; }
            QComboBox QAbstractItemView { background-color: white; color: black; selection-background-color: #bbdefb; selection-color: black; outline: 0px; border: 1px solid #ccc; }
            QComboBox QAbstractItemView::item { padding: 5px; min-height: 25px; }
            QComboBox QAbstractItemView::item:selected, QComboBox QAbstractItemView::item:hover { background-color: #bbdefb; color: black; }
        """)
        self.cb_branch.addItem("All Branches")
        
        self.chk_date = QCheckBox("Date Filter:")
        self.chk_date.setChecked(False)
        self.chk_date.setStyleSheet("font-weight: bold; font-size: 13px; color: #2c3e50;")
        self.chk_date.stateChanged.connect(self.toggle_date_filters)
        
        self.dt_from = QDateEdit()
        self.dt_from.setCalendarPopup(True)
        self.dt_from.setDisplayFormat("dd/MM/yyyy")
        self.dt_from.setSpecialValueText("Select Date")
        self.dt_from.setDate(self.dt_from.minimumDate())
        self.dt_from.setStyleSheet("padding: 5px; border: 1px solid #bdc3c7; border-radius: 3px;")
        self.dt_from.setEnabled(False)
        
        lbl_to = QLabel("To:")
        lbl_to.setStyleSheet("font-weight: bold; font-size: 13px;")
        
        self.dt_to = QDateEdit()
        self.dt_to.setCalendarPopup(True)
        self.dt_to.setDisplayFormat("dd/MM/yyyy")
        self.dt_to.setSpecialValueText("Select Date")
        self.dt_to.setDate(self.dt_to.minimumDate())
        self.dt_to.setStyleSheet("padding: 5px; border: 1px solid #bdc3c7; border-radius: 3px;")
        self.dt_to.setEnabled(False)

        btn_search = QPushButton("🔍 Load Report")
        btn_search.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_search.setStyleSheet("background-color: #2980b9; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold;")
        btn_search.clicked.connect(self.load_data)
        
        btn_export = QPushButton("📊 Export to Excel")
        btn_export.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_export.setStyleSheet("background-color: #27ae60; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold;")
        btn_export.clicked.connect(self.export_excel)
        
        btn_close = QPushButton("🚪 Close")
        btn_close.setShortcut("Esc")
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.setStyleSheet("background-color: #c0392b; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold;")
        btn_close.clicked.connect(self.close)
        
        h_layout1.addWidget(lbl_branch)
        h_layout1.addWidget(self.cb_branch)
        h_layout1.addSpacing(10)
        h_layout1.addWidget(self.chk_date)
        h_layout1.addWidget(self.dt_from)
        h_layout1.addWidget(lbl_to)
        h_layout1.addWidget(self.dt_to)
        
        # --- Header Row 2: Actions ---
        h_layout2 = QHBoxLayout()
        h_layout2.addStretch()
        h_layout2.addWidget(btn_search)
        h_layout2.addWidget(btn_export)
        h_layout2.addWidget(btn_close)
        
        layout.addLayout(h_layout1)
        layout.addLayout(h_layout2)
        
        # --- Table Setup ---
        self.headers = [
            "Model Category", "Model Code", "Model Variant", "Frame Number", "Engine No/Motor No",
            "Color", "Color Code", "Type", "Description Name", "Product Name (MTOC)",
            "Network Code", "Network Type", "Network Name", "Inventory Location", 
            "Order Status", "Order Type", "Transfer Order No", "Date Of Order Placement",
            "Process Shipment Date", "Physical Status", "Vehicle Status", "Transferred By"
        ]
        
        self.table = QTableWidget()
        self.table.setColumnCount(len(self.headers))
        self.table.setHorizontalHeaderLabels(self.headers)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setStyleSheet("""
            QTableWidget { background-color: white; border: 1px solid #bdc3c7; font-size: 12px; } 
            QHeaderView::section { background-color: #34495e; color: white; padding: 6px; font-weight: bold; border: 1px solid #2c3e50; }
        """)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        layout.addWidget(self.table)
        
        # Status label for total count
        self.lbl_total = QLabel("Total Records: 0")
        self.lbl_total.setStyleSheet("font-weight: bold; color: #2c3e50; font-size: 13px;")
        layout.addWidget(self.lbl_total)
        
        # Initialize Data
        self.load_branches()
        QTimer.singleShot(100, self.load_data)

    def load_branches(self):
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT BranchName FROM Branches ORDER BY OrderIndex ASC")
            rows = cursor.fetchall()
            conn.close()
            
            # LALDARWAJA ko list se exclude kar rahe hain kyunki wo main branch hai
            branches = [r[0] for r in rows if r[0] and r[0].upper() != "LALDARWAJA"]
            if branches:
                self.cb_branch.addItems(branches)
            else:
                self.cb_branch.addItems(["Odhav", "Naroda", "Bapunagar", "Paldi", "Saraspur", "Master Honda"])
        except Exception:
            self.cb_branch.addItems(["Odhav", "Naroda", "Bapunagar", "Paldi", "Saraspur", "Master Honda"])

    def toggle_date_filters(self):
        is_checked = self.chk_date.isChecked()
        self.dt_from.setEnabled(is_checked)
        self.dt_to.setEnabled(is_checked)

    def load_data(self):
        self.table.setRowCount(0)
        try:
            conn = self.controller.get_db_connection()
            cursor = conn.cursor()
            
            # Base Query - Fetching only transferred vehicles (TransferOrderNo is not null)
            query = """
                SELECT ModelCategory, ModelCode, ModelVariant, FrameNo, EngineNo, 
                       Color, ColorCode, TypeName, DescriptionName, MTOC, 
                       NetworkCode, NetworkType, NetworkName, InventoryLocation, 
                       OrderStatus, OrderType, TransferOrderNo, DateOfOrderPlacement, 
                       ProcessShipmentDate, PhysicalStatus, VehicleStatus, TransferredBy 
                FROM VehicleStock 
                WHERE TransferOrderNo IS NOT NULL AND TransferOrderNo != ''
            """
            
            # Apply Filters
            params = []
            branch = self.cb_branch.currentText()
            if branch != "All Branches":
                # Branch Code database se fetch karke filter lagayenge
                cursor.execute("SELECT BranchCode FROM Branches WHERE BranchName = %s", (branch,))
                b_row = cursor.fetchone()
                branch_code = b_row[0] if b_row else ""
                
                if branch_code:
                    query += " AND (NetworkCode = %s OR InventoryLocation LIKE %s OR InventoryLocation LIKE %s OR NetworkName = %s)"
                    params.extend([branch_code, f"%{branch_code}%", f"%{branch}%", branch])
                else:
                    query += " AND (NetworkName = %s OR InventoryLocation LIKE %s)"
                    params.extend([branch, f"%{branch}%"])
                
            if self.chk_date.isChecked():
                if self.dt_from.date() == self.dt_from.minimumDate() or self.dt_to.date() == self.dt_to.minimumDate():
                    QMessageBox.warning(self, "Invalid Date", "Please select valid 'From' and 'To' dates.")
                    return
                    
                from_date = self.dt_from.date().toString("yyyy-MM-dd")
                to_date = self.dt_to.date().toString("yyyy-MM-dd")
                query += " AND SystemTransferDate >= %s AND SystemTransferDate <= %s"
                params.append(from_date)
                params.append(to_date)
                
            query += " ORDER BY TransferOrderNo DESC"
            
            cursor.execute(query, tuple(params))
            rows = cursor.fetchall()
            conn.close()
            
            self.table.setRowCount(len(rows))
            for i, row_data in enumerate(rows):
                for j, val in enumerate(row_data):
                    self.table.setItem(i, j, QTableWidgetItem(str(val) if val else ""))
                    
            self.table.resizeColumnsToContents()
            self.lbl_total.setText(f"Total Records: {len(rows)}")
            
        except Exception as e:
            QMessageBox.warning(self, "Database Error", f"Could not load report:\n{str(e)}")

    def export_excel(self):
        import pandas as pd # <-- BUG FIX: Dynamic Import (Prevent Crash)
        if self.table.rowCount() == 0:
            QMessageBox.warning(self, "No Data", "There is no data to export.")
            return
            
        path, _ = QFileDialog.getSaveFileName(self, "Save Report", "Stock_Transferred_Report.xlsx", "Excel Files (*.xlsx)")
        if path:
            try:
                data = []
                for row in range(self.table.rowCount()):
                    row_data = []
                    for col in range(self.table.columnCount()):
                        item = self.table.item(row, col)
                        row_data.append(item.text() if item else "")
                    data.append(row_data)
                
                df = pd.DataFrame(data, columns=self.headers)
                df.to_excel(path, index=False)
                QMessageBox.information(self, "Success", "Report exported successfully!")
            except Exception as e:
                QMessageBox.critical(self, "Export Failed", f"Could not save file:\n{str(e)}")

class DatabaseBackupDialog(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("Database Backup Utility")
        self.resize(550, 300)
        self.setStyleSheet("background-color: #f4f6f9; font-family: 'Segoe UI', sans-serif;")
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)
        
        lbl_title = QLabel("💾 Database Backup Utility")
        lbl_title.setStyleSheet("font-size: 20px; font-weight: bold; color: #2980b9;")
        lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(lbl_title)
        
        group = QGroupBox("Backup Details")
        group.setStyleSheet("""
            QGroupBox { font-weight: bold; background-color: white; border: 1px solid #bdc3c7; border-radius: 6px; margin-top: 10px; font-size: 14px; }
            QGroupBox::title { subcontrol-origin: margin; left: 15px; padding: 0 5px; color: #2c3e50; }
        """)
        
        form_layout = QGridLayout(group)
        form_layout.setContentsMargins(15, 25, 15, 15)
        form_layout.setVerticalSpacing(15)
        
        lbl_dbname = QLabel("Database Name:")
        lbl_dbname.setStyleSheet("font-weight: bold; color: #34495e; font-size: 13px;")
        form_layout.addWidget(lbl_dbname, 0, 0)
        
        self.e_dbname = QLineEdit()
        self.e_dbname.setText(self.controller.db_config.get('database', 'hirise_automation'))
        self.e_dbname.setReadOnly(True)
        self.e_dbname.setStyleSheet("padding: 8px; background-color: #e2e8f0; border: 1px solid #bdc3c7; border-radius: 4px; color: #333; font-size: 13px;")
        form_layout.addWidget(self.e_dbname, 0, 1)
        
        lbl_path = QLabel("Select Backup Path:")
        lbl_path.setStyleSheet("font-weight: bold; color: #34495e; font-size: 13px;")
        form_layout.addWidget(lbl_path, 1, 0)
        
        path_layout = QHBoxLayout()
        self.e_path = QLineEdit()
        self.e_path.setPlaceholderText("Select a folder to save backup...")
        self.e_path.setStyleSheet("padding: 8px; background-color: white; border: 1px solid #bdc3c7; border-radius: 4px; color: #333; font-size: 13px;")
        
        last_path = self.controller.get_last_backup_path()
        if last_path:
            self.e_path.setText(last_path)
        
        btn_browse = QPushButton("Browse")
        btn_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_browse.setStyleSheet("background-color: #7f8c8d; color: white; padding: 8px 15px; border-radius: 4px; font-weight: bold; font-size: 13px;")
        btn_browse.clicked.connect(self.browse_path)
        
        path_layout.addWidget(self.e_path)
        path_layout.addWidget(btn_browse)
        form_layout.addLayout(path_layout, 1, 1)
        
        lbl_last = QLabel("Last Backup Date:")
        lbl_last.setStyleSheet("font-weight: bold; color: #34495e; font-size: 13px;")
        form_layout.addWidget(lbl_last, 2, 0)
        
        self.lbl_last_backup = QLabel(self.controller.get_last_backup_date())
        self.lbl_last_backup.setStyleSheet("font-weight: bold; color: #27ae60; font-size: 14px;")
        form_layout.addWidget(self.lbl_last_backup, 2, 1)
        
        layout.addWidget(group)
        
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        
        btn_start = QPushButton("🚀 Start Backup")
        btn_start.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_start.setStyleSheet("background-color: #27ae60; color: white; padding: 10px 20px; border-radius: 4px; font-weight: bold; font-size: 14px;")
        btn_start.clicked.connect(self.start_backup)
        btn_layout.addWidget(btn_start)
        
        btn_exit = QPushButton("🚪 Exit")
        btn_exit.setShortcut("Esc")
        btn_exit.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_exit.setStyleSheet("background-color: #c0392b; color: white; padding: 10px 20px; border-radius: 4px; font-weight: bold; font-size: 14px;")
        btn_exit.clicked.connect(self.close)
        btn_layout.addWidget(btn_exit)
        
        layout.addLayout(btn_layout)

    def browse_path(self):
        start_dir = self.e_path.text().strip()
        folder = QFileDialog.getExistingDirectory(self, "Select Backup Folder", start_dir)
        if folder:
            self.e_path.setText(folder)

    def start_backup(self):
        path = self.e_path.text().strip()
        if not path:
            QMessageBox.warning(self, "Validation Error", "Please browse and select a backup folder first.")
            return
        
        try:
            file_path, last_date = self.controller.execute_backup(path)
            self.lbl_last_backup.setText(last_date)
            QMessageBox.information(self, "Backup Success", f"Database successfully backed up at:\n{file_path}")
        except Exception as e:
            QMessageBox.critical(self, "Backup Failed", f"An error occurred:\n{e}\n\nEnsure XAMPP MySQL is running.")

class StaticMasterDialog(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("Static Master")
        self.resize(600, 400)
        self.setStyleSheet("background-color: #f4f6f9; font-family: 'Segoe UI', sans-serif;")
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)
        
        lbl_title = QLabel("📌 Static Master")
        lbl_title.setStyleSheet("font-size: 20px; font-weight: bold; color: #2c3e50;")
        lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(lbl_title)
        
        self.table = QTableWidget()
        self.table.setColumnCount(2)
        self.table.setHorizontalHeaderLabels(["Enquiry Master", "Category"])
        self.table.setRowCount(5)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setStyleSheet("""
            QTableWidget { background-color: white; border: 1px solid #bdc3c7; border-radius: 4px; font-size: 14px; }
            QHeaderView::section { background-color: #34495e; color: white; padding: 10px; font-weight: bold; border: none; }
            QTableWidget::item { padding: 4px; }
            QTableWidget::item:selected { background-color: #3498db; color: white; }
        """)
        self.table.verticalHeader().setDefaultSectionSize(38)
        
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.itemChanged.connect(lambda *args: hasattr(self, 'btn_save') and self.btn_save.setEnabled(True))
        
        masters = [
            "Enquiry Type",
            "Customer Type",
            "Enquiry Source",
            "Customer Category",
            "Enquiry Category"
        ]
        
        for i, master in enumerate(masters):
            self.table.setItem(i, 0, QTableWidgetItem(master))
            
            # Category column as Dropdown (QComboBox)
            combo = QComboBox()
            combo.setItemDelegate(QStyledItemDelegate())
            if master == "Enquiry Type":
                combo.addItems(["Walk-In", "Telephonic", "Digital", "Outdoor Activity"])
            elif master == "Customer Type":
                combo.addItems(["First Time Buyer", "Additional Buyer", "Replacement Buyer"])
            elif master == "Customer Category":
                combo.addItems(["Individual", "Corporate", "CSD", "DGS&D", "Govt. Bodies", "KPKB"])
            elif master == "Enquiry Category":
                combo.addItems(["Exchange With ELV", "Individual", "Institutional Customer", "Best Deal Vehicle"])
            elif master == "Enquiry Source":
                combo.addItems(["Banner", "Banner / Leaflet", "Call at Showroom", "Canopy", "Cold Calling", "Corporate Activity", "Demo Van", "Digital Campaign", "Display Activity", "Door 2 Door Activity", "EV Concept Store", "Exchange", "FM Campaign", "Facebook", "Friend", "Hoarding", "Inst. Activity", "Leaflet", "Mall Activity", "Mall Activity / Mela", "Mela", "My Honda App", "Newspaper", "Online Booking", "Online Finance", "Outdoor Activity", "Radio", "Relative", "Roadshow", "Safety Activity", "Showroom", "Showroom Walkin", "TV", "Tag", "Tagging", "Wall Wrap", "Website", "Workshop"])
            combo.setStyleSheet("""
                QComboBox { combobox-popup: 0; background-color: transparent; color: black; border: none; padding: 0px 8px; font-size: 13px; }
                QComboBox::drop-down { border: none; background: transparent; }
                QComboBox QAbstractItemView { 
                    background-color: white; color: #2c3e50; 
                    selection-background-color: #3498db; selection-color: white; 
                    border: 1px solid #bdc3c7; border-radius: 4px; outline: none; 
                }
                QComboBox QAbstractItemView::item { padding: 6px 10px; }
                QComboBox QAbstractItemView QScrollBar:vertical { 
                    width: 10px; background: #ecf0f1; margin: 0px; border-radius: 4px;
                }
                QComboBox QAbstractItemView QScrollBar::handle:vertical { 
                    background: #95a5a6; border-radius: 4px; min-height: 20px;
                }
                QComboBox QAbstractItemView QScrollBar::handle:vertical:hover { background: #7f8c8d; }
                QComboBox QAbstractItemView QScrollBar::add-line:vertical, 
                QComboBox QAbstractItemView QScrollBar::sub-line:vertical { 
                    width: 0px; height: 0px; border: none; background: none; 
                }
                QComboBox QAbstractItemView QScrollBar::up-arrow:vertical, QComboBox QAbstractItemView QScrollBar::down-arrow:vertical { 
                    background: none; width: 0px; height: 0px; border: none; 
                }
                QComboBox QAbstractItemView QScrollBar::add-page:vertical, 
                QComboBox QAbstractItemView QScrollBar::sub-page:vertical { 
                    background: none; border: none; 
                }
            """)
            combo.setMaxVisibleItems(3)
            combo.view().setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.table.setCellWidget(i, 1, combo)
            
        layout.addWidget(self.table)
        
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)
        btn_layout.addStretch()
        
        self.btn_add = QPushButton("➕ Add")
        self.btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add.setStyleSheet("""
            QPushButton { background-color: #3498db; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #a0cfee; color: #ffffff; }
        """)
        self.btn_add.clicked.connect(self.action_add)

        self.btn_edit = QPushButton("✏ Edit")
        self.btn_edit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_edit.setStyleSheet("""
            QPushButton { background-color: #f39c12; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #fadcb3; color: #ffffff; }
        """)
        self.btn_edit.clicked.connect(self.action_edit)

        self.btn_save = QPushButton("💾 Save")
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.setStyleSheet("""
            QPushButton { background-color: #27ae60; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #a8dcb9; color: #ffffff; }
        """)
        self.btn_save.clicked.connect(self.save_changes)
        
        self.btn_cancel = QPushButton("↩ Cancel")
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.setStyleSheet("""
            QPushButton { background-color: #95a5a6; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #d5dbdb; color: #ffffff; }
        """)
        self.btn_cancel.clicked.connect(self.action_cancel)

        self.btn_del = QPushButton("❌ Delete")
        self.btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_del.setStyleSheet("""
            QPushButton { background-color: #e74c3c; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #f5b7b1; color: #ffffff; }
        """)
        self.btn_del.clicked.connect(self.delete_record)
        
        self.btn_exit = QPushButton("🚪 Exit")
        self.btn_exit.setShortcut("Esc")
        self.btn_exit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_exit.setStyleSheet("""
            QPushButton { background-color: #7f8c8d; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background-color: #bdc3c7; color: #ffffff; }
        """)
        self.btn_exit.clicked.connect(self.close)
        
        btn_layout.addWidget(self.btn_add)
        btn_layout.addWidget(self.btn_edit)
        btn_layout.addWidget(self.btn_save)
        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_del)
        btn_layout.addWidget(self.btn_exit)
        btn_layout.addStretch()

        layout.addLayout(btn_layout)
        
        self.set_fields_locked(True)

    def set_fields_locked(self, locked):
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers if locked else QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed)
        
        for row in range(self.table.rowCount()):
            widget = self.table.cellWidget(row, 1)
            if isinstance(widget, QComboBox):
                widget.setEnabled(True)
                
        if locked:
            self.btn_save.setEnabled(False)
        self.btn_cancel.setEnabled(not locked)
        self.btn_add.setEnabled(locked)
        self.btn_edit.setEnabled(locked)
        self.btn_del.setEnabled(locked)

    def action_add(self):
        self.set_fields_locked(False)
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem("New Master"))
        
        combo = QComboBox()
        combo.setItemDelegate(QStyledItemDelegate())
        combo.setStyleSheet("""
            QComboBox { background-color: transparent; color: black; border: none; padding: 0px 8px; font-size: 13px; }
            QComboBox::drop-down { border: none; background: transparent; }
            QComboBox QAbstractItemView { 
                background-color: white; color: #2c3e50; 
                selection-background-color: #3498db; selection-color: white; 
                border: 1px solid #bdc3c7; border-radius: 4px; outline: none; 
            }
            QComboBox QAbstractItemView::item { padding: 6px 10px; }
            QComboBox QAbstractItemView QScrollBar:vertical { 
                width: 6px; background: transparent; margin: 0px; border: none;
            }
            QComboBox QAbstractItemView QScrollBar::handle:vertical { 
                background: #bdc3c7; border-radius: 3px; min-height: 20px; margin: 0px; 
            }
            QComboBox QAbstractItemView QScrollBar::handle:vertical:hover { background: #95a5a6; }
            QComboBox QAbstractItemView QScrollBar::add-line:vertical { 
                height: 0px; subcontrol-position: bottom; subcontrol-origin: margin; 
            }
            QComboBox QAbstractItemView QScrollBar::sub-line:vertical { 
                height: 0px; subcontrol-position: top; subcontrol-origin: margin; 
            }
            QComboBox QAbstractItemView QScrollBar::up-arrow:vertical, QComboBox QAbstractItemView QScrollBar::down-arrow:vertical { 
                background: none; width: 0px; height: 0px; border: none; 
            }
            QComboBox QAbstractItemView QScrollBar::add-page:vertical, 
            QComboBox QAbstractItemView QScrollBar::sub-page:vertical { 
                background: none; border: none; 
            }
        """)
        combo.setMaxVisibleItems(3)
        combo.view().setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.setCellWidget(row, 1, combo)
        
        self.table.scrollToBottom()
        self.table.setCurrentCell(row, 0)

    def action_edit(self):
        if self.table.currentRow() < 0:
            QMessageBox.warning(self, "Action Required", "Please select a record to edit.")
            return
        self.set_fields_locked(False)

    def action_cancel(self):
        self.set_fields_locked(True)

    def save_changes(self):
        QMessageBox.information(self, "Success", "Data Saved Successfully!")
        self.set_fields_locked(True)

    def delete_record(self):
        row = self.table.currentRow()
        if row >= 0:
            if QMessageBox.question(self, "Confirm Delete", "Are you sure you want to delete this record?") == QMessageBox.StandardButton.Yes:
                self.table.removeRow(row)
        else:
            QMessageBox.warning(self, "Select Record", "Please select a record to delete.")