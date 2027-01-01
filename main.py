import sys
import ctypes
import os

from PIL import ImageGrab

from ctypes import wintypes

from PySide6.QtCore import (
    QAbstractNativeEventFilter,
    QSettings,
    QPoint,
    QRect,
    Qt,
)

from PySide6.QtGui import (
    QColor, 
    QPainter, 
    QPen, 
    QRegion,
    QKeySequence,
    QImage,
)

from PySide6.QtWidgets import (
    QApplication,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
    QKeySequenceEdit,
)


class FrameWindow(QWidget):
    """The visible frame used to mark the screenshot area."""

    def __init__(self):
        super().__init__()

        self.setWindowTitle("Frame")
        self.resize(600, 400)

        # Remove the normal Windows title bar and borders.
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)

        # Allow the window to have a transparent background.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        # Keep the frame above other windows.
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)

        self.setWindowFlag(
            Qt.WindowType.WindowTransparentForInput,
            True,
        )

    def paintEvent(self, event):
        """Draw the frame border."""
        painter = QPainter(self)

        pen = QPen(Qt.GlobalColor.white)
        pen.setWidth(3)

        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        painter.drawRect(self.rect().adjusted(1, 1, -2, -2))

    def set_click_through(self):
        """Make the frame ignore mouse and keyboard input."""
        self.setWindowFlag(
            Qt.WindowType.WindowTransparentForInput,
            True,
        )
        self.show()


    def set_interactive(self):
        """Allow the frame to receive input."""
        self.setWindowFlag(
            Qt.WindowType.WindowTransparentForInput,
            False,
        )
        self.show()

class AdjustmentOverlay(QWidget):
    """Transparent surface used to select the frame's rectangle."""

    def __init__(self, control_panel):
        super().__init__()

        self.control_panel = control_panel

        self.start_point = QPoint()
        self.current_point = QPoint()
        self.dragging = False

        # Remove normal window decorations.
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)

        # Keep the adjustment surface above normal applications.
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)

        # Make the surface transparent.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        # We need mouse movement while dragging.
        self.setMouseTracking(True)

    def start(self):
        """Cover the entire Windows virtual desktop."""
        virtual_geometry = QRect()

        for screen in QApplication.screens():
            virtual_geometry = virtual_geometry.united(screen.geometry())

        self.setGeometry(virtual_geometry)

        self.show()
        self.raise_()

        # Keep the control panel accessible above the adjustment surface.
        self.control_panel.raise_()

    def mousePressEvent(self, event):
        """Begin selecting a rectangle."""
        if event.button() == Qt.MouseButton.LeftButton:
            self.start_point = event.globalPosition().toPoint()
            self.current_point = self.start_point
            self.dragging = True
            self.update()

    def mouseMoveEvent(self, event):
        """Update the rectangle while dragging."""
        if self.dragging:
            self.current_point = event.globalPosition().toPoint()
            self.update()

    def mouseReleaseEvent(self, event):
        """Finish selecting the rectangle."""
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.dragging
        ):
            self.current_point = event.globalPosition().toPoint()
            self.dragging = False

            selected_rect = QRect(
                self.start_point,
                self.current_point,
            ).normalized()

            if selected_rect.width() > 10 and selected_rect.height() > 10:
                self.control_panel.set_frame_geometry(selected_rect)

            self.update()

    def paintEvent(self, event):
        """Draw the rectangle currently being selected."""
        painter = QPainter(self)

        # Paint the overlay with an almost completely transparent color.
        # This keeps the overlay visually invisible while allowing it
        # to receive mouse input.
        painter.fillRect(
            self.rect(),
            QColor(0, 0, 0, 1),
        )

        if not self.dragging:
            return

        pen = QPen(Qt.GlobalColor.white)
        pen.setWidth(3)

        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        selection = QRect(
            self.mapFromGlobal(self.start_point),
            self.mapFromGlobal(self.current_point),
        ).normalized()

        painter.drawRect(selection)

    def keyPressEvent(self, event):
        """Handle keyboard input while adjusting the frame."""
        if event.key() == Qt.Key.Key_Escape:
            self.control_panel.finish_adjustment()
            return

        super().keyPressEvent(event)

    def start(self):
        """Cover the entire Windows virtual desktop."""
        virtual_geometry = QRect()

        for screen in QApplication.screens():
            virtual_geometry = virtual_geometry.united(screen.geometry())

        self.setGeometry(virtual_geometry)

        self.update_input_region()

        self.show()
        self.raise_()

        # Keep the control panel accessible above the adjustment surface.
        self.control_panel.raise_()
        self.setFocus()

    def update_input_region(self):
        """Allow mouse input to reach the control panel."""
        overlay_region = QRegion(self.rect())

        panel_global_rect = self.control_panel.frameGeometry()

        panel_local_rect = QRect(
            self.mapFromGlobal(panel_global_rect.topLeft()),
            panel_global_rect.size(),
        )

        overlay_region = overlay_region.subtracted(
            QRegion(panel_local_rect)
        )

        self.setMask(overlay_region)

class GlobalHotkey(QAbstractNativeEventFilter):
    """Register and receive a configurable Windows global hotkey."""

    HOTKEY_ID = 1
    WM_HOTKEY = 0x0312

    MOD_CONTROL = 0x0002
    MOD_ALT = 0x0001
    MOD_SHIFT = 0x0004
    MOD_WIN = 0x0008

    def __init__(self, callback, key_sequence):
        super().__init__()

        self.callback = callback
        self.registered = False

        self.set_key_sequence(key_sequence)

    def set_key_sequence(self, key_sequence):
        """Change the registered global hotkey."""

        self.unregister()

        if key_sequence.isEmpty():
            return

        combination = key_sequence[0]

        qt_key = combination.key()
        qt_modifiers = combination.keyboardModifiers()

        modifiers = 0

        if qt_modifiers & Qt.KeyboardModifier.ControlModifier:
            modifiers |= self.MOD_CONTROL

        if qt_modifiers & Qt.KeyboardModifier.AltModifier:
            modifiers |= self.MOD_ALT

        if qt_modifiers & Qt.KeyboardModifier.ShiftModifier:
            modifiers |= self.MOD_SHIFT

        if qt_modifiers & Qt.KeyboardModifier.MetaModifier:
            modifiers |= self.MOD_WIN

        virtual_key = self.qt_key_to_virtual_key(qt_key)

        if virtual_key is None:
            raise ValueError(
                f"Unsupported hotkey key: {qt_key}"
            )

        registered = ctypes.windll.user32.RegisterHotKey(
            None,
            self.HOTKEY_ID,
            modifiers,
            virtual_key,
        )

        if not registered:
            raise RuntimeError(
                "Could not register the selected global hotkey."
            )

        self.registered = True

    @staticmethod
    def qt_key_to_virtual_key(qt_key):
        """Convert common Qt keys to Windows virtual-key codes."""

        # Letters A-Z
        if Qt.Key.Key_A <= qt_key <= Qt.Key.Key_Z:
            return qt_key

        # Numbers 0-9
        if Qt.Key.Key_0 <= qt_key <= Qt.Key.Key_9:
            return qt_key

        # Function keys
        function_keys = {
            Qt.Key.Key_F1: 0x70,
            Qt.Key.Key_F2: 0x71,
            Qt.Key.Key_F3: 0x72,
            Qt.Key.Key_F4: 0x73,
            Qt.Key.Key_F5: 0x74,
            Qt.Key.Key_F6: 0x75,
            Qt.Key.Key_F7: 0x76,
            Qt.Key.Key_F8: 0x77,
            Qt.Key.Key_F9: 0x78,
            Qt.Key.Key_F10: 0x79,
            Qt.Key.Key_F11: 0x7A,
            Qt.Key.Key_F12: 0x7B,
        }

        return function_keys.get(qt_key)

    def nativeEventFilter(self, event_type, message):
        """Handle native Windows events."""

        if event_type == "windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))

            if msg.message == self.WM_HOTKEY:
                if msg.wParam == self.HOTKEY_ID:
                    self.callback()
                    return True, 0

        return False, 0

    def unregister(self):
        """Release the currently registered global hotkey."""

        if self.registered:
            ctypes.windll.user32.UnregisterHotKey(
                None,
                self.HOTKEY_ID,
            )

            self.registered = False

class ControlPanel(QWidget):
    """The main control panel for the Screenshot Framing application."""

    def __init__(self):
        super().__init__()

        self.setWindowTitle("Screenshot Framing")
        self.setMinimumSize(350, 250)

        # Create the frame and adjustment overlay.
        self.frame = FrameWindow()
        self.settings = QSettings(
            "Kjell Falk",
            "Screenshot Framer",
        )

        self.adjustment_overlay = AdjustmentOverlay(self)
        self.adjusting = False

        # Main layout
        main_layout = QVBoxLayout()

        # Frame section
        frame_group = QGroupBox("Frame")
        frame_layout = QVBoxLayout()

        self.place_button = QPushButton("Place Frame")
        self.place_button.clicked.connect(self.toggle_adjustment)

        frame_layout.addWidget(self.place_button)
        frame_group.setLayout(frame_layout)

        # Visibility section
        visibility_group = QGroupBox("Visibility")
        visibility_layout = QVBoxLayout()

        self.show_button = QPushButton("Show Frame")
        self.show_button.clicked.connect(self.toggle_frame_visibility)

        visibility_layout.addWidget(self.show_button)
        visibility_group.setLayout(visibility_layout)

        # Destination section
        destination_group = QGroupBox("Destination")
        destination_layout = QVBoxLayout()

        destination_label = QLabel("Save screenshots to:")
        self.destination_input = QLineEdit()

        destination_layout.addWidget(destination_label)
        destination_layout.addWidget(self.destination_input)

        destination_group.setLayout(destination_layout)

        # Hotkey section
        hotkey_group = QGroupBox("Hotkey")
        hotkey_layout = QVBoxLayout()

        hotkey_label = QLabel("Toggle frame:")
        self.toggle_hotkey_input = QKeySequenceEdit(
            QKeySequence("Ctrl+Alt+F")
        )

        capture_label = QLabel("Capture screenshot:")
        self.capture_hotkey_input = QKeySequenceEdit(
            QKeySequence("Ctrl+Shift+S")
        )

        self.toggle_hotkey_input.keySequenceChanged.connect(
            self.change_toggle_hotkey
        )

        hotkey_layout.addWidget(hotkey_label)
        hotkey_layout.addWidget(self.toggle_hotkey_input)

        hotkey_layout.addWidget(capture_label)
        hotkey_layout.addWidget(self.capture_hotkey_input)

        hotkey_group.setLayout(hotkey_layout)

        # Assemble the control panel.
        main_layout.addWidget(frame_group)
        main_layout.addWidget(visibility_group)
        main_layout.addWidget(destination_group)
        main_layout.addWidget(hotkey_group)

        self.setLayout(main_layout)

        saved_destination = self.settings.value(
            "destination/path",
            "",
        )

        self.destination_input.setText(saved_destination)

        self.destination_input.editingFinished.connect(
            self.save_destination
        )

        self.restore_frame_geometry()
        self.restore_frame_visibility()
        self.recover_frame_position()

    def toggle_adjustment(self):
        """Enter or exit frame adjustment mode."""
        if self.adjusting:
            self.finish_adjustment()
        else:
            self.start_adjustment()

    def start_adjustment(self):
        """Enter frame adjustment mode."""
        self.adjusting = True
        self.place_button.setText("Finish Adjustment")

        self.setWindowFlag(
            Qt.WindowType.WindowStaysOnTopHint,
            True,
        )

        self.show()
        self.adjustment_overlay.start()

        self.raise_()
        self.activateWindow()

    def finish_adjustment(self):
        """Exit frame adjustment mode."""
        self.adjusting = False
        self.place_button.setText("Place Frame")

        self.adjustment_overlay.hide()

        self.setWindowFlag(
            Qt.WindowType.WindowStaysOnTopHint,
            False,
        )
        self.show()

    def set_frame_geometry(self, geometry):
        """Apply a newly selected rectangle to the frame."""
        self.frame.setGeometry(geometry)
        self.frame.set_click_through()
        self.frame.show()
        self.show_button.setText("Hide Frame")
        self.save_frame_geometry()

    def toggle_frame_visibility(self):
        """Show or hide the frame."""
        if self.frame.isVisible():
            self.frame.hide()
            self.show_button.setText("Show Frame")
        else:
            self.frame.show()
            self.show_button.setText("Hide Frame")

        self.settings.setValue(
            "frame/visible",
            self.frame.isVisible(),
        )

    def save_destination(self):
        """Save the screenshot destination path."""
        destination = self.destination_input.text().strip()

        self.settings.setValue(
            "destination/path",
            destination,
        )

    def save_frame_geometry(self):
        """Save the frame's current position and size."""
        geometry = self.frame.geometry()

        self.settings.setValue("frame/x", geometry.x())
        self.settings.setValue("frame/y", geometry.y())
        self.settings.setValue("frame/width", geometry.width())
        self.settings.setValue("frame/height", geometry.height())

    def restore_frame_geometry(self):
        """Restore the saved frame position and size."""
        if not self.settings.contains("frame/x"):
            return

        x = self.settings.value("frame/x", type=int)
        y = self.settings.value("frame/y", type=int)
        width = self.settings.value("frame/width", type=int)
        height = self.settings.value("frame/height", type=int)

        self.frame.setGeometry(x, y, width, height)

    def restore_frame_visibility(self):
        """Restore the frame's saved visibility state."""
        visible = self.settings.value(
            "frame/visible",
            True,
            type=bool,
        )

        if visible:
            self.frame.show()
            self.show_button.setText("Hide Frame")
        else:
            self.frame.hide()
            self.show_button.setText("Show Frame")

    def frame_position_is_visible(self):
        """Return True if the saved Frame overlaps an available monitor."""
        frame_rect = self.frame.geometry()

        for screen in QApplication.screens():
            screen_rect = screen.availableGeometry()

            if frame_rect.intersects(screen_rect):
                return True

        return False

    def recover_frame_position(self):
        """Move the Frame onto an available display if necessary."""
        if self.frame_position_is_visible():
            return

        screen = QApplication.primaryScreen()
        screen_rect = screen.availableGeometry()

        frame_rect = self.frame.geometry()

        x = screen_rect.left() + 50
        y = screen_rect.top() + 50

        self.frame.setGeometry(
            x,
            y,
            frame_rect.width(),
            frame_rect.height()
        )

    def closeEvent(self, event):
        """Close the Frame and then exit the application."""
        self.frame.close()
        QApplication.instance().quit()
        event.accept()

    def change_toggle_hotkey(self, key_sequence):
        """Update the global Toggle Frame hotkey."""

        try:
            hotkey.set_key_sequence(key_sequence)
        except (RuntimeError, ValueError):
            self.toggle_hotkey_input.setKeySequence(
                QKeySequence("Ctrl+Alt+F")
            )
            
    def capture_screenshot(self):
        """Capture the area enclosed by the frame."""

        was_visible = self.frame.isVisible()

        if was_visible:
            self.frame.hide()

        geometry = self.frame.geometry()

        screenshot = ImageGrab.grab(
            bbox=(
                geometry.left(),
                geometry.top(),
                geometry.right() + 1,
                geometry.bottom() + 1,
            ),
            all_screens=True,
        )

        if was_visible:
            self.frame.show()

        destination = self.destination_input.text().strip()

        if not destination:
            destination = "."

        screenshot_path = os.path.join(
            destination,
            "RENAME_ME.png",
        )

        screenshot.save(screenshot_path)

        clipboard_image = screenshot.convert("RGBA")
        image_data = clipboard_image.tobytes("raw", "RGBA")

        qimage = QImage(
            image_data,
            clipboard_image.width,
            clipboard_image.height,
            QImage.Format.Format_RGBA8888,
        ).copy()

        QApplication.clipboard().setImage(qimage)
    

app = QApplication(sys.argv)

control_panel = ControlPanel()
control_panel.show()

hotkey = GlobalHotkey(
    control_panel.toggle_frame_visibility,
    control_panel.toggle_hotkey_input.keySequence(),
)

app.installNativeEventFilter(hotkey)
app.aboutToQuit.connect(hotkey.unregister)

capture_hotkey = GlobalHotkey(
    control_panel.capture_screenshot,
    control_panel.capture_hotkey_input.keySequence(),
)

app.installNativeEventFilter(capture_hotkey)
app.aboutToQuit.connect(capture_hotkey.unregister)

sys.exit(app.exec())