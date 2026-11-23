import sys
import os
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor
from PyQt6.QtCore import Qt

from controller import HiRiseAutomation
from dashboard import DashboardWindow

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    
    # Global stylesheet for Dropdown menus (QComboBox) to make text visible
    app.setStyleSheet("""
        QComboBox QAbstractItemView {
            selection-background-color: #bbdefb;
            selection-color: #000000;
        }
        QComboBox QAbstractItemView::item:hover,
        QComboBox QAbstractItemView::item:selected {
            background-color: #bbdefb;
            color: #000000;
        }
        QMenu::item:selected {
            background-color: #bbdefb;
            color: #000000;
        }
        QCalendarWidget QToolButton {
            color: #000000;
        }
        QCalendarWidget QSpinBox {
            color: #000000;
        }
        QCalendarWidget QToolButton:hover,
        QCalendarWidget QToolButton:pressed {
            background-color: #bbdefb;
            color: #000000;
        }
        /* -- Modern Scrollbar with Hidden Arrows -- */
        QScrollBar:vertical {
            border: none;
            background: #f4f6f9;
            width: 10px;
            margin: 0px;
            border-radius: 4px;
        }
        QScrollBar::handle:vertical {
            background: #bdc3c7;
            border-radius: 4px;
            min-height: 20px;
        }
        QScrollBar::handle:vertical:hover {
            background: #95a5a6;
        }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
            width: 0px;
            height: 0px;
            background: none;
            border: none;
        }
        QScrollBar::up-arrow:vertical, QScrollBar::down-arrow:vertical {
            width: 0px;
            height: 0px;
            background: none;
            border: none;
        }
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
            background: none;
        }
        QScrollBar:horizontal {
            border: none;
            background: #f4f6f9;
            height: 10px;
            margin: 0px;
            border-radius: 4px;
        }
        QScrollBar::handle:horizontal {
            background: #bdc3c7;
            border-radius: 4px;
            min-width: 20px;
        }
        QScrollBar::handle:horizontal:hover {
            background: #95a5a6;
        }
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
            width: 0px;
            height: 0px;
            background: none;
            border: none;
        }
        QScrollBar::left-arrow:horizontal, QScrollBar::right-arrow:horizontal {
            width: 0px;
            height: 0px;
            background: none;
            border: none;
        }
        QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
            background: none;
        }
    """)

    # --- Set Application Logo ---
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("HiRise.Automation.System")
        
        logo_base = r"E:\HIRISE BACKUP\Honda Logo"
        # Prefer PNG/JPG for high quality smooth scaling
        for ext in [".png", ".jpg", ".jpeg", ".ico"]:
            if os.path.exists(logo_base + ext):
                pixmap = QPixmap(logo_base + ext)
                if not pixmap.isNull():
                    # Create a high-res square pixmap for clear and large taskbar icon
                    icon_size = 256
                    logo_size = 230  # Leave slight margin for 3D shadow
                    
                    scaled_logo = pixmap.scaled(logo_size, logo_size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                    
                    square_pixmap = QPixmap(icon_size, icon_size)
                    square_pixmap.fill(Qt.GlobalColor.transparent)
                    
                    painter = QPainter(square_pixmap)
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                    
                    x = (icon_size - scaled_logo.width()) // 2
                    y = (icon_size - scaled_logo.height()) // 2 - 5  # Shift up slightly for shadow
                    
                    # Create 3D Shadow Effect
                    shadow_pixmap = scaled_logo.copy()
                    shadow_painter = QPainter(shadow_pixmap)
                    shadow_painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
                    shadow_painter.fillRect(shadow_pixmap.rect(), QColor(0, 0, 0, 120))  # Dark shadow
                    shadow_painter.end()
                    
                    # Draw shadow with offset
                    painter.drawPixmap(x + 4, y + 6, shadow_pixmap)
                    
                    # Draw actual logo on top
                    painter.drawPixmap(x, y, scaled_logo)
                    painter.end()
                    
                    app.setWindowIcon(QIcon(square_pixmap))
                break
    except:
        pass
    
    controller = HiRiseAutomation()
    dashboard = DashboardWindow(controller)
    controller.main_window = dashboard
    dashboard.show()
    dashboard.raise_()
    dashboard.activateWindow()


    try:
        sys.exit(app.exec())
    except KeyboardInterrupt:
        print("\nProgram stopped by user. Exiting...")
        sys.exit(0)