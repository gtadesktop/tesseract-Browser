#!/usr/bin/env python3
import os
import sys
import socket
import re
import json
import requests
from urllib.parse import urlparse
from cryptography.fernet import Fernet
from PyQt5.QtCore import Qt, QUrl, pyqtSignal, QStringListModel
from PyQt5.QtGui import QKeySequence, QIcon
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QTabWidget, QWidget,
    QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton,
    QToolBar, QAction, QDialog, QCheckBox, QDialogButtonBox,
    QMessageBox, QLabel, QCompleter, QStyleFactory, QSizePolicy,
    QComboBox, QListWidget, QListWidgetItem, QMenu, QFileDialog
)
from PyQt5.QtWebEngineWidgets import (
    QWebEngineView, QWebEngineProfile, QWebEnginePage,
    QWebEngineSettings
)

# ──────────────────────────────────────────────────────────────────────────────
# Polyfill für crypto.randomUUID()
# ──────────────────────────────────────────────────────────────────────────────
POLYFILL_RANDOMUUID = """
if (!crypto.randomUUID) {
    crypto.randomUUID = () => {
        const s4 = ()=>Math.floor((1+Math.random())*0x10000).toString(16).substring(1);
        return `${s4()}${s4()}-${s4()}-${s4()}${s4()}${s4()}`;
    }
}
"""

# ──────────────────────────────────────────────────────────────────────────────
# NEUER CSP-Fix für Styling und Skripte (Video-Wiedergabe korrigiert)
# Diese Version ist robuster und erlaubt jetzt auch explizit Medienquellen.
# ──────────────────────────────────────────────────────────────────────────────
ROBUST_CSP_FIX_SCRIPT = """
    // Entferne zuerst alle bestehenden CSP-Meta-Tags, um Konflikte zu vermeiden.
    var existingMetaTags = document.querySelectorAll('meta[http-equiv="Content-Security-Policy"]');
    existingMetaTags.forEach(function(tag) {
        tag.parentNode.removeChild(tag);
    });

    // Erstelle und füge einen neuen, permissiveren CSP-Meta-Tag hinzu.
    // Hinzugefügt: "media-src 'self' https: blob:;" um die Videowiedergabe zu ermöglichen
    var meta = document.createElement('meta');
    meta.setAttribute('http-equiv', 'Content-Security-Policy');
    meta.setAttribute('content', "default-src 'self' https:; style-src 'self' 'unsafe-inline' https:; script-src 'self' 'unsafe-eval' https:; media-src 'self' https: blob:;");
    document.head.appendChild(meta);
"""

# ──────────────────────────────────────────────────────────────────────────────
# Pfade, Schlüssel, Config, Session & History
# ──────────────────────────────────────────────────────────────────────────────
KEY_FILE = "nexus.key"
SESSION_FILE = "session.nexus"
HISTORY_FILE = "history.nexus"

# Erzeuge oder lade Fernet-Schlüssel
if not os.path.exists(KEY_FILE):
    with open(KEY_FILE, "wb") as f:
        f.write(Fernet.generate_key())
with open(KEY_FILE, "rb") as f:
    CIPHER = Fernet(f.read())

# Suchmaschinen-Vorlagen
SEARCH_ENGINES = {
    "Google": "https://www.google.com/search?q={}",
    "DuckDuckGo": "https://duckduckgo.com/?q={}",
    "Ecosia": "https://www.ecosia.org/search?q={}",
    "Bing": "https://www.bing.com/search?q={}"
}

# Default-Einstellungen
CONFIG = {
    "startpage_url": "nexus:startpage",
    "search_url": "https://www.google.com/search?q={}",
    "https_only": True,
    "session_confirm": True,
    "save_history": True,
    "speedtunnel": False,
    "shortcuts": {
        "new_tab": "Ctrl+T",
        "close_tab": "Ctrl+W",
        "next_tab": "Ctrl+Tab",
        "prev_tab": "Ctrl+Shift+Tab",
        "show_overview": "Ctrl+H",
        "open_settings": "Ctrl+E"
    }
}

def encrypt(obj):
    """Verschlüsselt ein Python-Objekt."""
    return CIPHER.encrypt(json.dumps(obj).encode())

def decrypt(blob):
    """Entschlüsselt einen Byte-Blob in ein Python-Objekt."""
    return json.loads(CIPHER.decrypt(blob).decode())

def save_data(path, data):
    """Speichert Daten verschlüsselt in einer Datei."""
    with open(path, "wb") as f:
        f.write(encrypt(data))

def load_data(path):
    """
    Lädt verschlüsselte Daten aus einer Datei und gibt eine leere Liste zurück,
    wenn die Datei nicht existiert oder korrupte Daten enthält.
    """
    if not os.path.exists(path):
        return []
    try:
        with open(path, "rb") as f:
            data = decrypt(f.read())
            # Stelle sicher, dass die geladenen Daten eine Liste sind
            if isinstance(data, list):
                return data
            else:
                print(f"Warnung: Die Datei '{path}' enthält ungültige Daten und wird ignoriert.")
                return []
    except Exception as e:
        print(f"Fehler beim Laden von '{path}': {e}")
        return []

def get_ip():
    """Gibt die lokale IP-Adresse zurück."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return "127.0.0.1"

def get_weather():
    """Ruft Wetterinformationen ab."""
    try:
        r = requests.get("https://wttr.in/?format=3", timeout=3)
        if r.status_code == 200:
            return r.text
    except:
        pass
    return "Wetter nicht verfügbar"

def extract_domain(url):
    """Extrahiert die Domain aus einer URL."""
    try:
        # urlparse zerlegt die URL in ihre Bestandteile
        parsed_url = urlparse(url)
        # Die Netloc ist der Hostname + Port. Wir wollen nur den Hostname.
        return parsed_url.hostname or url
    except ValueError:
        return url

# ──────────────────────────────────────────────────────────────────────────────
# Settings-Dialog
# ──────────────────────────────────────────────────────────────────────────────
class SettingsDialog(QDialog):
    """Ein Dialogfenster für die Browsereinstellungen."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Nexus Einstellungen")
        self.resize(450, 250)

        # Verbessertes Styling für den Dialog und die Checkboxen
        self.setStyleSheet(
            """
            QDialog { background-color: #2c2c2c; color: #f0f0f0; }
            QLabel { color: #f0f0f0; }
            QLineEdit, QComboBox { background-color: #3e3e3e; color: #f0f0f0; border: 1px solid #5a5a5a; border-radius: 4px; padding: 5px; }
            QComboBox::drop-down { border: none; }
            QComboBox::down-arrow { image: url(data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMjQiIGhlaWdodD0iMjQiIHZpZXdCb3g9IjAgMCAyNCAyNCIgZmlsbD0ibm9uZSIgeG1sbnM9Imh0dHA6Ly93d3cuc2luY290ZXguY29tLyI+PHBhdGggZD0iTTE4LjM3IDIuODk5OTljLTAuNDA1NCAwLTAuNzk2NSAwLjE2MTQtMS4wODUgMC40NDlwbC01LjI4IDUuMjhsLTUuMjgtNS4yOGMtMC41OTA2LTAuNTkwNi0xLjU0OS0wLjU5MDYtMi4xMzk2IDBsMS43NzU1IDEuNzc1NWMtMC4wMTgzIDAuMDA2NS0wLjAzNjcgMC4wMTM3LTAuMDU1OSAwLjAyMDRzLTAuMDM4NyAwLjAxNTEtMC4wNTY1IDAuMDIyNGwtMi4xMjQyIDIuMTI0MmMtMC41ODcgMC41ODctMC41ODcgMS41MzU3IDAgMi4xMjI2bDYuMzY1IDYuMzY1OWMtMC4wMDYzIDAuMDIxNi0wLjAwOTggMC4wMzQtMC4wMjY4IDAuMDU5NmwtMy4xNDUzIDMuMTQ1OWMtMC41OTA2IDAuNTkwNi0wLjU5MDYgMS41NDg0IDAgMi4xMzk2YzAuNTkwNiAwLjU5MDYgMS41NDg0IDAuNTkwNiAyLjEzOTYgMEw5Ljk3IDE3LjIyNDJMMTEuNjUyOSAxNS41NDEzYzAuNTc1NiAwLjU3NTYgMS40ODc3IDAuNjAyNSAyLjA4MTUgMC4wMjQyYzAuMjI3LTAuMjIxOSAwLjM3NzQtMC41MTg0IDAuNDMyLTAuODUxNWMtMC4wNDU0IDAuMzMxOC0wLjE5NTU1IDAuNjI3My0wLjQyMjMgMC44MzkzYy0wLjIyNDcgMC4yMjE5LTAuNTIzNyAwLjM3ODQtMC44NjI3IDAuNDMzNmwtMS45MDc4MS45Mzc5MmMwLjAwOTIgMC4wMTA3IDAuMDE3MSAwLjAyMDkgMC4wMjQzIDAuMDMxOGwtMS42Mjc5IDEuNjI4MmMwLjU5MDYgMC41OTA2LTEuNTQ4NCAwLjU5MDYtMi4xMzk2IDBjLTAuNTkwNi0wLjU5MDYtMC41OTA2LTEuNTQ4NCAwLTIuMTM5NkwyMS45MDk2IDQuMDE5OWMtMC4yODg0LTAuMjg3My0wLjY3OTktMC40NDg1LTEuMDg1NC0wLjQ0ODVIMTkuOTYzMWwwLjcwNzEtMC43MDcxYzAuMzA5My0wLjMwOTMgMC43MTUtMC40NTc1IDEuMjIyMi0wLjU5NTAwLjE0NDEtMC4wMTUgMC4yNzU5LTAuMDU0OSAwLjQxMDEtMC4wNTQ5aDYuMjAyYzEuMjgyIDAgMi4zMDk2IDEuMDI4MyAyLjMwOTYgMi4zMDk2djguMzgzOWMwIDEuMjgyLTEuMDI4MyAyLjMwOTYtMi4zMDk2IDIuMzA5NmMtMC43NjA4IDAtMS40NzMtMC4zMjUxLTEuOTk0LTAuODUxNkwxMi42MjggMTMuMTA4YzAuMDA2MiAwLjAxMTcgMC4wMDkzIDAuMDIxMiAwLjAxNjkgMC4wMzQ0bC0yLjIyODIgMi4yMjgyYy0wLjU5MDYgMC41OTA2LTEuNTQ4NCAwLjU5MDYtMi4xMzk2IDBjLTAuNTkwNi0wLjU5MDYtMC41OTA2LTEuNTQ4NCAwLTIuMTM5NmwzLjIzODgtMy4yMzg3YzAuNTEyMy0wLjU2NjcgMS41MzYtMC44OTY4IDAuOTY5Ny0xLjM2MDQtYy0wLjI5NjEtMC4yMzY1LTAuNjQ3MS0wLjI5NjUtMC45NzAyLTAuNDU0NmwtMy40Mjk0LTMuNDI5N2MtMC4yODk3LTAuMjktMC41Mjg4IDAtMC45NjQyYzAtMC42Mjk2LTAuNTExMi0xLjE0MDgtMS4xNDA4LTEuMTQwOGMtMC4zNDU1IDAtMC42NTM4IDAuMTU3OC0wLjkwNjIgMC40MThsLTMuMTg5NSAzLjE4OThjLTAuNDM2Ni0wLjI3MjMtMC43OTU0LTAuNDk1NC0xLjA0ODEtMC42MDc5di0wLjIxMzktMS4xMzEzLTAuNDkwMi0x.NjUwNS0wLjQ4NzdjLTAuNDc2OSAwLjAwMjgtMC45NjkgMC4yMjQyLTEuMzU2OCAwLjUyNTFjLTAuMzg3OSAwLjMwMS0wLjczMTMgMC43MTM3LTAuOTEyMyAxLjE0MzItMC4xMjI2IDAuMjkyMS0wLjIxMzkgMC41ODc1LTAuMjYzNSAwLjg1MjdjLTAuNDMxNS0wLjIxMTktMC43NjU2LTAuMjIxOS0x.MTk3OC0wLjIyMTk-eiIgZmlsbD0iI2YwZjBmMCIvPjwvc3ZnPg==); }
            QCheckBox { color: #f0f0f0; }
            /* Explicit styling for the checkbox indicator to ensure visibility */
            QCheckBox::indicator {
                width: 20px;
                height: 20px;
                border: 2px solid #5a5a5a;
                border-radius: 4px;
                background-color: #3e3e3e;
            }
            /* Styling for the checked state */
            QCheckBox::indicator:checked {
                background-color: #00ffcc;
                border: 2px solid #00ffcc;
                image: url(data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSIyNCIgaGVpZ2h0PSIyNCIgdmlld0JveD0iMCAwIDI0IDI0IiBmaWxsPSJub25lIiBzdHJva2U9IiMxZTE3MWQiIHN0cm9rZS13aWR0aD0iMiIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIiBzdHJva2UtbGluZWpvaW49InJvdW5kIj48cG9seWxpbmUgcG9pbnRzPSIyMCA2IDkgMTcgNCAxMiI+PC9wb2x5bGluZT48L3N2Zz4=);
            }
            QDialogButtonBox QPushButton { background-color: #555; color: #fff; border: none; padding: 8px 16px; border-radius: 4px; }
            QDialogButtonBox QPushButton:hover { background-color: #777; }
            """
        )

        layout = QVBoxLayout(self)

        self.cb_start = QLineEdit(CONFIG["startpage_url"])
        layout.addWidget(self._labeled("Startseite-URL:", self.cb_start))

        self.search_combo = QComboBox()
        self.search_combo.addItems(list(SEARCH_ENGINES.keys()))

        current_search_name = "Benutzerdefiniert"
        for name, url_template in SEARCH_ENGINES.items():
            if url_template == CONFIG["search_url"]:
                current_search_name = name
                break

        self.search_combo.addItem(current_search_name)
        self.search_combo.setCurrentText(current_search_name)

        self.custom_search_url = QLineEdit(CONFIG["search_url"] if current_search_name == "Benutzerdefiniert" else "")
        layout.addWidget(self._labeled("Oder eigene URL ({}):", self.custom_search_url))

        def toggle_custom_url_field():
            is_custom = self.search_combo.currentText() == "Benutzerdefiniert"
            self.custom_search_url.setVisible(is_custom)
            self.custom_search_url.setPlaceholderText(
                "https://example.com/search?q={}" if is_custom else ""
            )

        self.search_combo.currentTextChanged.connect(toggle_custom_url_field)
        toggle_custom_url_field()

        self.chk_https = QCheckBox("Nur HTTPS erlauben")
        self.chk_https.setChecked(CONFIG["https_only"])
        layout.addWidget(self.chk_https)

        self.chk_history = QCheckBox("Verlauf speichern")
        self.chk_history.setChecked(CONFIG["save_history"])
        layout.addWidget(self.chk_history)

        self.chk_confirm = QCheckBox("Session-Bestätigung")
        self.chk_confirm.setChecked(CONFIG["session_confirm"])
        layout.addWidget(self.chk_confirm)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _labeled(self, text, widget):
        """Hilfsfunktion zum Erstellen eines Labels mit einem Widget."""
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel(text)
        hl.addWidget(lbl)
        hl.addWidget(widget)
        return w

    def apply(self):
        """Wendet die neuen Einstellungen an."""
        CONFIG["startpage_url"] = self.cb_start.text().strip()

        search_name = self.search_combo.currentText()
        if search_name in SEARCH_ENGINES:
            CONFIG["search_url"] = SEARCH_ENGINES[search_name]
        else:
            CONFIG["search_url"] = self.custom_search_url.text().strip()

        CONFIG["https_only"] = self.chk_https.isChecked()
        CONFIG["save_history"] = self.chk_history.isChecked()
        CONFIG["session_confirm"] = self.chk_confirm.isChecked()

# ──────────────────────────────────────────────────────────────────────────────
# Verlauf-Dialog
# ──────────────────────────────────────────────────────────────────────────────
class HistoryDialog(QDialog):
    """Ein Dialogfenster zur Anzeige und Verwaltung des Browser-Verlaufs."""
    urlSelected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Browser-Verlauf")
        self.setMinimumSize(600, 400)
        self.setStyleSheet(
            """
            QDialog { background-color: #2c2c2c; color: #f0f0f0; }
            QListWidget { background-color: #1e1e1e; border: 1px solid #5a5a5a; }
            QListWidget::item { padding: 8px; border-bottom: 1px solid #3c3c3c; }
            QListWidget::item:hover { background-color: #3e3e3e; }
            QListWidget::item:selected { background-color: #007bff; color: white; }
            QPushButton { background-color: #555; color: #fff; border: none; padding: 8px 16px; border-radius: 4px; }
            QPushButton:hover { background-color: #777; }
            """
        )

        layout = QVBoxLayout(self)

        self.history_list = QListWidget()
        self.history_list.itemDoubleClicked.connect(self.on_item_double_clicked)
        layout.addWidget(self.history_list)

        buttons_layout = QHBoxLayout()
        clear_button = QPushButton("Verlauf löschen")
        clear_button.clicked.connect(self.clear_history)
        buttons_layout.addWidget(clear_button)
        layout.addLayout(buttons_layout)

        self.load_history()

    def load_history(self):
        """Lädt den Verlauf aus der Datei und füllt die Liste."""
        self.history_list.clear()
        history_data = load_data(HISTORY_FILE)
        for entry in history_data:
            if isinstance(entry, dict):
                title = entry.get("title") or "Unbekannte Seite"
                domain = entry.get("domain") or "Keine Domain"
                url = entry.get("url") or "#"
                item_text = f"<b>{title}</b><br><small>{domain}</small>"
                item = QListWidgetItem()
                item.setText(item_text)
                item.setData(Qt.UserRole, url)
                self.history_list.addItem(item)

    def on_item_double_clicked(self, item):
        """Öffnet die URL eines doppelt geklickten Eintrags in einem neuen Tab."""
        url = item.data(Qt.UserRole)
        if url:
            self.urlSelected.emit(url)
            self.accept()

    def clear_history(self):
        """Löscht den gesamten Verlauf."""
        reply = QMessageBox.question(
            self, "Verlauf löschen",
            "Möchtest du den gesamten Verlauf wirklich löschen?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            save_data(HISTORY_FILE, [])
            self.history_list.clear()
            QMessageBox.information(self, "Gelöscht", "Der Verlauf wurde erfolgreich gelöscht.")

# ──────────────────────────────────────────────────────────────────────────────
# Browser-Tab
# ──────────────────────────────────────────────────────────────────────────────
class BrowserTab(QWidget):
    """Ein einzelner Browser-Tab mit QWebEngineView."""
    fullscreenRequested = pyqtSignal(bool)

    def __init__(self, parent):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.parent_window = parent

        self.view = QWebEngineView()
        self.page = QWebEnginePage(QWebEngineProfile.defaultProfile(), self.view)
        self.view.setPage(self.page)

        settings = self.view.settings()
        settings.setAttribute(QWebEngineSettings.FullScreenSupportEnabled, True)
        settings.setAttribute(QWebEngineSettings.JavascriptCanOpenWindows, True)
        settings.setAttribute(QWebEngineSettings.DnsPrefetchEnabled, True)
        settings.setAttribute(QWebEngineSettings.SpatialNavigationEnabled, True)

        self.page.fullScreenRequested.connect(self.on_fullscreen_request)
        self.page.featurePermissionRequested.connect(self.onFeatureRequested)

        self.view.loadFinished.connect(self.on_load_finished)
        self.view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self.create_context_menu)
        self.layout.addWidget(self.view)

    def create_context_menu(self, pos):
        """
        Erstellt und zeigt ein benutzerdefiniertes Kontextmenü an.
        """
        menu = QMenu(self.view)
        
        # Zurück-Aktion
        back_action = QAction("Zurück", self)
        back_action.setEnabled(self.view.page().history().canGoBack())
        back_action.triggered.connect(self.view.back)
        menu.addAction(back_action)
        
        # Vorwärts-Aktion
        forward_action = QAction("Vorwärts", self)
        forward_action.setEnabled(self.view.page().history().canGoForward())
        forward_action.triggered.connect(self.view.forward)
        menu.addAction(forward_action)

        # Neu laden-Aktion
        reload_action = QAction("Neu laden", self)
        reload_action.triggered.connect(self.view.reload)
        menu.addAction(reload_action)
        
        menu.addSeparator()

        # Seite speichern-Aktion
        save_action = QAction("Seite speichern", self)
        save_action.triggered.connect(self.save_page)
        menu.addAction(save_action)

        # Seitenquelltext anzeigen-Aktion
        view_source_action = QAction("Seitenquelltext anzeigen", self)
        view_source_action.triggered.connect(self.view_source)
        menu.addAction(view_source_action)

        # Zeigt das Menü an der Cursor-Position an
        menu.exec_(self.view.mapToGlobal(pos))

    def save_page(self):
        """Speichert die aktuelle Seite als HTML-Datei."""
        options = QFileDialog.Options()
        file_name, _ = QFileDialog.getSaveFileName(
            self, "Seite speichern",
            self.view.title() + ".html",
            "HTML-Dateien (*.html);;Alle Dateien (*)",
            options=options
        )
        if file_name:
            self.view.page().save(
                file_name,
                QWebEnginePage.CompleteHtmlSaveFormat
            )

    def view_source(self):
        """Öffnet den Quelltext der Seite in einem neuen Tab."""
        def open_source_tab(html_content):
            html_content = html_content.replace('"', '\\"')
            html_content = html_content.replace('\n', '\\n')
            self.parent_window.new_tab(f'data:text/html,<html><body><pre>{html_content}</pre></body></html>')

        self.view.page().toHtml(open_source_tab)

    def on_load_finished(self, ok):
        """Wird aufgerufen, wenn eine Seite fertig geladen wurde."""
        if ok:
            self.page.runJavaScript(POLYFILL_RANDOMUUID)
            self.page.runJavaScript(ROBUST_CSP_FIX_SCRIPT)

    def onFeatureRequested(self, url, feature):
        """
        Behandelt Feature-Anfragen von Web-Inhalten.
        Prüft auf 'fullscreen' und 'geolocation'.
        """
        if feature in (QWebEnginePage.Geolocation, QWebEnginePage.MediaAudioCapture, QWebEnginePage.MediaVideoCapture):
            self.page.setFeaturePermission(
                url, feature, QWebEnginePage.PermissionGrantedByUser
            )
        elif feature == QWebEnginePage.FullScreenVideo:
            # Fallback für ältere QtWebEngine-Versionen, die FullScreenVideo nicht kennen
            self.page.setFeaturePermission(
                url, QWebEnginePage.FullScreenVideo, QWebEnginePage.PermissionGrantedByUser
            )
        elif feature.name().decode('utf-8') in ['fullscreen', 'media']:
             self.page.setFeaturePermission(
                url, feature, QWebEnginePage.PermissionGrantedByUser
            )

    def on_fullscreen_request(self, request):
        """
        Behandelt Vollbild-Anfragen von Web-Inhalten.
        """
        request.accept()
        self.fullscreenRequested.emit(request.toggleOn())

    def update_history(self, url, title):
        """
        Aktualisiert die History-Datei mit der neuen URL, dem Titel und der Domain.
        """
        if not CONFIG["save_history"]:
            return

        hist = load_data(HISTORY_FILE)
        new_entry = {
            "url": url,
            "title": title,
            "domain": extract_domain(url)
        }

        hist = [entry for entry in hist if isinstance(entry, dict) and entry.get("url") != url]
        hist.insert(0, new_entry)
        if len(hist) > 100:
            hist = hist[:100]

        save_data(HISTORY_FILE, hist)
        self.parent_window.hist = hist
        self.parent_window.update_completer_from_history()


    def load_url(self, raw):
        """
        Lädt eine URL oder führt eine Suche durch.
        """
        url = raw.strip()
        if not url:
            return

        if url == "nexus:startpage":
            file_path = os.path.abspath("startpage.html")
            self.view.load(QUrl.fromLocalFile(file_path))
            return
        elif url == "nexus:speedtunnel":
            ok = QMessageBox.warning(
                self.parent_window, "SpeedTunnel",
                "SpeedTunnel benötigt viel Leistung und kann ruckeln.\nFortsetzen?",
                QMessageBox.Ok | QMessageBox.Cancel
            )
            if ok == QMessageBox.Cancel:
                CONFIG["speedtunnel"] = False
                self.load_url("nexus:startpage")
            else:
                CONFIG["speedtunnel"] = True
                self.load_url("nexus:startpage")
            return

        if not re.match(r"^https?://", url):
            if "." in url and not " " in url:
                url = "https://" + url if not url.startswith("https://") else url
            else:
                q = requests.utils.quote(url)
                url = CONFIG["search_url"].format(q)

        if CONFIG["https_only"] and url.startswith("http://"):
            url = url.replace("http://", "https://", 1)

        self.view.load(QUrl(url))
        self.view.titleChanged.connect(lambda title: self.update_history(self.view.url().toString(), title))


# ──────────────────────────────────────────────────────────────────────────────
# Hauptfenster
# ──────────────────────────────────────────────────────────────────────────────
class BrowserMain(QMainWindow):
    """Das Hauptfenster des Browsers mit Tabs und Toolbar."""
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Nexus Browser")
        self.resize(1920, 1080)

        self.setStyleSheet(
            """
            QMainWindow { background-color: #1e1e1e; }
            QTabWidget::pane { border: 1px solid #3c3c3c; background: #2c2c2c; }
            QTabWidget::tab-bar { left: 5px; }
            QTabBar::tab {
                background: #3c3c3c; color: #f0f0f0; border: 1px solid #5a5a5a;
                border-bottom-color: #2c2c2c; border-top-left-radius: 4px;
                border-top-right-radius: 4px; padding: 8px 16px; min-width: 100px;
            }
            QTabBar::tab:selected, QTabBar::tab:hover {
                background: #2c2c2c; border-color: #5a5a5a; border-bottom-color: #2c2c2c;
            }
            QTabBar::tab:selected { color: #ffffff; }
            QToolBar { background-color: #1e1e1e; padding: 4px; border: none; }
            QLineEdit { background-color: #3e3e3e; color: #f0f0f0; border: 1px solid #5a5a5a;
                        border-radius: 12px; padding: 4px 10px; }
            QPushButton { background-color: #3e3e3e; color: #f0f0f0; border: none;
                          border-radius: 12px; padding: 6px 12px; font-weight: bold; }
            QPushButton:hover { background-color: #555555; }
            """
        )

        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.update_urlbar_from_tab)
        self.setCentralWidget(self.tabs)

        self.tabs.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabs.customContextMenuRequested.connect(self.show_tab_context_menu)

        self.toolbar = QToolBar()
        self.addToolBar(self.toolbar)
        self.toolbar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        for ico, fn in [("◀", self.go_back), ("▶", self.go_forward),
                        ("⟳", self.reload), ("🏠", self.go_home)]:
            btn = QPushButton(ico)
            btn.clicked.connect(fn)
            self.toolbar.addWidget(btn)

        self.urlbar = QLineEdit()
        self.hist = load_data(HISTORY_FILE)
        completion_list = [h.get("title") or h.get("domain") for h in self.hist if isinstance(h, dict)]
        self.completer = QCompleter(self)
        self.completer.setModel(QStringListModel(completion_list))
        self.completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.urlbar.setCompleter(self.completer)

        self.urlbar.returnPressed.connect(self.load_current_url)
        self.toolbar.addWidget(self.urlbar)

        self.urlbar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        for ico, fn in [("+", self.new_tab),
                        ("🗂️", self.show_overview),
                        ("⏱️", self.show_history_dialog),
                        ("⚙️", self.open_settings)]:
            btn = QPushButton(ico)
            btn.clicked.connect(fn)
            self.toolbar.addWidget(btn)

        for name, seq in CONFIG["shortcuts"].items():
            action = QAction(self)
            action.setShortcut(QKeySequence(seq))
            action.triggered.connect(getattr(self, name))
            self.addAction(action)

        self.restore_session()

    def show_tab_context_menu(self, position):
        """Zeigt das Kontextmenü für die Tabs an."""
        from PyQt5.QtWidgets import QMenu
        menu = QMenu(self)
        history_action = menu.addAction("Verlauf anzeigen")
        action = menu.exec_(self.tabs.mapToGlobal(position))
        if action == history_action:
            self.show_history_dialog()

    def show_history_dialog(self):
        """Öffnet das Verlaufs-Dialogfenster."""
        dlg = HistoryDialog(self)
        dlg.urlSelected.connect(self.new_tab)
        dlg.exec_()
        self.update_completer_from_history()

    def update_completer_from_history(self):
        """Aktualisiert die Vervollständigungsliste basierend auf dem Verlauf."""
        self.hist = load_data(HISTORY_FILE)
        completion_list = [h.get("title") or h.get("domain") for h in self.hist if isinstance(h, dict)]
        self.completer.setModel(QStringListModel(completion_list))

    def toggle_fullscreen(self, on):
        """Schaltet den Vollbildmodus des Hauptfensters um."""
        if on:
            self.toolbar.setVisible(False)
            self.tabs.tabBar().setVisible(False)
            self.showFullScreen()
        else:
            self.toolbar.setVisible(True)
            self.tabs.tabBar().setVisible(True)
            self.showNormal()

    def next_tab(self):
        """Wechselt zum nächsten Tab."""
        self.switch_tab(1)

    def prev_tab(self):
        """Wechselt zum vorherigen Tab."""
        self.switch_tab(-1)

    def new_tab(self, url=None):
        """
        Öffnet einen neuen Tab mit der angegebenen URL.
        """
        tab = BrowserTab(self)
        tab.fullscreenRequested.connect(self.toggle_fullscreen)
        idx = self.tabs.addTab(tab, "Neue Seite")
        self.tabs.setCurrentIndex(idx)

        url_to_load = url or CONFIG["startpage_url"]
        tab.load_url(url_to_load)

        tab.view.iconChanged.connect(lambda ic, i=idx: self.tabs.setTabIcon(i, ic))
        tab.view.titleChanged.connect(lambda t, i=idx: self.tabs.setTabText(i, t))
        tab.view.urlChanged.connect(lambda u: self.update_urlbar_if_active(u, idx))

    def close_tab(self, idx):
        """Schließt einen Tab."""
        self.tabs.removeTab(idx)
        if self.tabs.count() == 0:
            self.new_tab()

    def current_tab(self):
        """Gibt den aktuell aktiveN Tab zurück."""
        return self.tabs.currentWidget()

    def load_current_url(self):
        """Läd die URL aus der Adressleiste."""
        raw_text = self.urlbar.text()
        url_to_load = raw_text

        if raw_text == "nexus:settings":
            self.open_settings()
            return
        elif raw_text == "nexus:history":
            self.show_history_dialog()
            return
        elif raw_text == "nexus:startpage":
            self.go_home()
            return

        self.current_tab().load_url(url_to_load)

    def go_back(self):
        """Geht eine Seite zurück."""
        self.current_tab().view.back()

    def go_forward(self):
        """Geht eine Seite vorwärts."""
        self.current_tab().view.forward()

    def reload(self):
        """Lädt die aktuelle Seite neu."""
        self.current_tab().view.reload()

    def go_home(self):
        """Geht zur Startseite."""
        self.current_tab().load_url(CONFIG["startpage_url"])

    def switch_tab(self, step=1):
        """Wechselt zwischen den Tabs."""
        count = self.tabs.count()
        if count < 2:
            return
        i = (self.tabs.currentIndex() + step) % count
        self.tabs.setCurrentIndex(i)

    def update_urlbar_from_tab(self, index):
        """
        Aktualisiert die URL-Bar, wenn der Tab wechselt.
        """
        if index != -1:
            url = self.tabs.widget(index).view.url().toString()
            self.urlbar.setText(url)
            self.urlbar.setCursorPosition(0)

    def update_urlbar_if_active(self, url, idx):
        """
        Aktualisiert die URL-Bar nur, wenn der Tab aktiv ist.
        """
        if self.tabs.currentIndex() == idx:
            self.urlbar.setText(url.toString())
            self.urlbar.setCursorPosition(0)

    def show_overview(self):
        """Zeigt eine Übersicht aller Tabs in einem Dialog an."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Tab-Übersicht")
        dlg.setStyleSheet(
            "QDialog { background-color: #2c2c2c; } QPushButton { background-color: #3e3e3e; color: #f0f0f0; border: none; padding: 8px 16px; border-radius: 4px; margin: 4px; } QPushButton:hover { background-color: #555; }"
        )
        lay = QVBoxLayout(dlg)
        for i in range(self.tabs.count()):
            tab_widget = self.tabs.widget(i)
            text = tab_widget.view.title() or extract_domain(tab_widget.view.url().toString()) or f"Tab {i+1}"
            btn = QPushButton(text)
            btn.clicked.connect(lambda _, x=i: (self.tabs.setCurrentIndex(x), dlg.accept()))
            lay.addWidget(btn)
        dlg.exec_()

    def open_settings(self):
        """Öffnet den Einstellungsdialog."""
        dlg = SettingsDialog(self)
        if dlg.exec_():
            dlg.apply()

    def restore_session(self):
        """Stellt die letzte Sitzung wieder her."""
        urls = load_data(SESSION_FILE)
        if urls and CONFIG["session_confirm"]:
            choice = QMessageBox.question(
                self, "Session wiederherstellen?",
                "Letzte Sitzung laden?", QMessageBox.Yes | QMessageBox.No
            )
            if choice != QMessageBox.Yes:
                urls = []
        if urls:
            for u in urls:
                self.new_tab(u)
        else:
            self.new_tab()

    def closeEvent(self, event):
        """Speichert die Sitzung beim Schließen des Browsers."""
        urls = [
            self.tabs.widget(i).view.url().toString()
            for i in range(self.tabs.count())
        ]
        if CONFIG["session_confirm"]:
            choice = QMessageBox.question(
                self, "Session speichern?",
                "Aktuelle Sitzung speichern?", QMessageBox.Yes | QMessageBox.No
            )
            if choice != QMessageBox.Yes:
                return event.accept()
        save_data(SESSION_FILE, urls)
        event.accept()

# ──────────────────────────────────────────────────────────────────────────────
# Startpage-Generator & App-Start
# ──────────────────────────────────────────────────────────────────────────────
def generate_startpage():
    """Generiert eine dynamische HTML-Startseite mit Standort-Wetter."""
    ip = get_ip()
    # Der statische Wetteraufruf wird entfernt, da die HTML-Seite dies nun dynamisch per JavaScript macht.
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Nexus Startseite</title>
<style>
    body {{
        font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
        background: #1e1e1e;
        color: #f0f0f0;
        padding: 50px;
        text-align: center;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        height: 100vh;
        margin: 0;
    }}
    h1 {{ color: #00ffcc; font-size: 2.5em; margin-bottom: 20px; }}
    .info p {{ margin: 4px 0; font-size: 1.1em; }}
    .weather {{ margin: 20px 0; font-size: 1.5em; }}
    #weather-data {{ font-weight: bold; color: #fff; }}
    .loading-indicator {{
        display: none;
        border: 4px solid #f3f3f3;
        border-top: 4px solid #00ffcc;
        border-radius: 50%;
        width: 30px;
        height: 30px;
        animation: spin 1s linear infinite;
        margin-top: 10px;
    }}
    @keyframes spin {{
        0% {{ transform: rotate(0deg); }}
        100% {{ transform: rotate(360deg); }}
    }}
    .error-message {{ color: #ff5555; font-size: 1.2em; }}
    .speed button {{
        padding: 12px 24px;
        margin: 10px;
        background: #333;
        color: #f0f0f0;
        border: none;
        border-radius: 20px;
        font-size: 1.2em;
        cursor: pointer;
        transition: background-color 0.3s;
    }}
    .speed button:hover {{ background: #555; }}
</style>
<script>
    // Funktion zum Abrufen des Wetters basierend auf dem Standort
    async function getWeatherByLocation(latitude, longitude) {{
        // API von Open-Meteo, um Wetterdaten abzurufen
        const apiUrl = `https://api.open-meteo.com/v1/forecast?latitude=${{latitude}}&longitude=${{longitude}}&current_weather=true`;
        
        try {{
            const response = await fetch(apiUrl);
            const data = await response.json();
            
            if (data && data.current_weather) {{
                const temperature = data.current_weather.temperature;
                const windspeed = data.current_weather.windspeed;
                document.getElementById('weather-data').innerHTML = 
                    `Temperatur: ${{temperature}} °C<br>Windgeschwindigkeit: ${{windspeed}} km/h`;
            }} else {{
                document.getElementById('weather-data').innerHTML = "Wetterdaten nicht verfügbar.";
            }}
        }} catch (error) {{
            document.getElementById('weather-data').innerHTML = "Fehler beim Abrufen der Wetterdaten.";
        }} finally {{
            document.getElementById('loading').style.display = 'none';
        }}
    }}

    // Funktion zum Abrufen des aktuellen Standorts
    function getLocationAndWeather() {{
        document.getElementById('loading').style.display = 'block';
        document.getElementById('weather-data').innerHTML = ''; // Ladeanzeige anzeigen
        
        if ("geolocation" in navigator) {{
            navigator.geolocation.getCurrentPosition(
                (position) => {{
                    // Standort erfolgreich ermittelt
                    getWeatherByLocation(position.coords.latitude, position.coords.longitude);
                }},
                (error) => {{
                    // Fehler beim Abrufen des Standorts oder Benutzer hat verweigert
                    document.getElementById('loading').style.display = 'none';
                    let errorMessage = "Standortbestimmung fehlgeschlagen.";
                    switch(error.code) {{
                        case error.PERMISSION_DENIED:
                            errorMessage = "Standortfreigabe verweigert.";
                            break;
                        case error.POSITION_UNAVAILABLE:
                            errorMessage = "Standortinformation nicht verfügbar.";
                            break;
                        case error.TIMEOUT:
                            errorMessage = "Zeitüberschreitung bei Standortbestimmung.";
                            break;
                    }}
                    document.getElementById('weather-data').innerHTML = `<span class="error-message">${{errorMessage}}</span>`;
                }}
            );
        }} else {{
            document.getElementById('loading').style.display = 'none';
            document.getElementById('weather-data').innerHTML = 
                "<span class='error-message'>Geolocation wird von diesem Browser nicht unterstützt.</span>";
        }}
    }}
    
    // Automatische Ausführung beim Laden der Seite
    window.onload = getLocationAndWeather;

    function loadSpeedTunnel() {{
        window.location.href = 'nexus:speedtunnel';
    }}
</script>
</head><body>
<h1>Willkommen im Nexus Browser</h1>
<div class="info">
    <p><b>IP:</b> {ip}</p>
    <div class="weather">
        <div id="weather-data"></div>
        <div id="loading" class="loading-indicator"></div>
    </div>
</div>
<div class="speed">
    <h2>Speed-Modi</h2>
    <button onclick="window.location.href='nexus:startpage'">SpeedDial</button>
    <button onclick="loadSpeedTunnel()">SpeedTunnel</button>
</div>
</body></html>"""

def main():
    """Hauptfunktion zum Starten der Anwendung."""
    app = QApplication(sys.argv)
    app.setStyle(QStyleFactory.create("Fusion"))

    profile = QWebEngineProfile.defaultProfile()
    profile.setHttpUserAgent(profile.httpUserAgent() + " NexusBrowser/0.5")

    with open("startpage.html", "w", encoding="utf-8") as f:
        f.write(generate_startpage())

    window = BrowserMain()
    window.show()
    sys.exit(app.exec_())

if __name__ == "__main__":
    main()