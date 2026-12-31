#!/usr/bin/env python3
"""One native planner window. Closing it releases the loopback port."""
import sys
import os
from pathlib import Path
from qt_compat import QLockFile, QUrl, Qt, QTimer, QIcon, QDesktopServices, QApplication, QMainWindow, QFileDialog, QMessageBox, QTabWidget, QWebEngineView, QWebEnginePage, QWebEngineProfile, QPrinter, QPrintDialog
from server import start, DATA, ROOT
from app_version import VERSION


class Page(QWebEnginePage):
    allowed_ports=[]
    def javaScriptConsoleMessage(self,level,message,line,source):
        print(f'Web console {level.name}: {message} ({source}:{line})',flush=True)
    def createWindow(self,kind):
        return self.owner.new_web_view().page()

    def acceptNavigationRequest(self,url,kind,isMainFrame):
        if isMainFrame and url.scheme()=='https':QDesktopServices.openUrl(url);return False
        return not isMainFrame or url.scheme() in ('about','blob') or (url.host()=='127.0.0.1' and url.port() in self.allowed_ports)


class Window(QMainWindow):
    def __init__(self,service):
        super().__init__(); self.service=service;service.native=True
        self.setWindowTitle(f'OpenDronePlanner {VERSION}'); self.setWindowIcon(QIcon(str(ROOT/'web/public/icon.svg'))); self.resize(1480,960)
        if service.study:self.setWindowTitle('OpenDronePlanner · Study library')
        if service.preview:self.setWindowTitle('OpenDronePlanner · Local preview')
        self.view=QWebEngineView(); self.profile=QWebEngineProfile('opendroneplanner',self)
        self.profile.setPersistentStoragePath(str(DATA/'browser')); self.profile.setCachePath(str(DATA/'cache'))
        self.tabs=QTabWidget()
        self.tabs.setTabBarAutoHide(True)
        self.tabs.addTab(self.view,'OpenDronePlanner')
        self.setCentralWidget(self.tabs)
        self.page=Page(self.profile,self.view);self.page.owner=self;self.page.allowed_ports=[service.server_port]; self.view.setPage(self.page)
        self.timer=QTimer(self);self.timer.timeout.connect(self.open_requested);self.timer.start(250)
        self.web_view=None
        self.picking=False
        self.page.printRequested.connect(self.print_page); self.profile.downloadRequested.connect(self.download); self.view.setUrl(QUrl(service.origin))
    def new_web_view(self):
        view=QWebEngineView();page=Page(self.profile,view);page.owner=self;page.allowed_ports=[self.service.server_port,self.service.processing.port];view.setPage(page)
        self.tabs.addTab(view,'WebODM · Maps, models & measurements');self.tabs.setCurrentWidget(view)
        page.printRequested.connect(self.print_page);return view
    def pick_folder(self):
        request=self.service.processing.browse
        if not request or self.picking or request['done'].is_set():return
        self.picking=True
        try:request['path']=QFileDialog.getExistingDirectory(self,'Choose where new captures are saved')
        finally:
            self.picking=False
            request['done'].set()
    def open_requested(self):
        self.pick_folder()
        url=self.service.processing.open_request
        if url:
            self.service.processing.open_request=None
            if self.web_view is None:self.web_view=self.new_web_view()
            self.web_view.page().allowed_ports=[self.service.server_port,self.service.processing.port]
            self.web_view.setUrl(QUrl(url));self.tabs.setCurrentWidget(self.web_view)
    def download(self,item):
        name,_=QFileDialog.getSaveFileName(self,'Save OpenDronePlanner export',str(Path.home()/'Downloads'/item.downloadFileName()))
        if name:
            item.setDownloadDirectory(str(Path(name).parent)); item.setDownloadFileName(Path(name).name); item.accept()
        else: item.cancel()
    def print_page(self):
        self.printer=QPrinter(QPrinter.PrinterMode.HighResolution)
        dialog=QPrintDialog(self.printer,self)
        if dialog.exec(): self.tabs.currentWidget().print(self.printer)
    def closeEvent(self,event):
        if not self.service.usb_lock.acquire(blocking=False):
            QMessageBox.information(self,'Controller operation in progress','Wait for the USB operation to finish before closing.'); event.ignore(); return
        try:
            self.close_if_idle(event)
        finally:
            self.service.usb_lock.release()
    def close_if_idle(self,event):
        # Block new controller requests through the upstream idle check and shutdown.
        try:
            if self.service.processing.engine_lock.locked() or self.service.processing.active():
                QMessageBox.information(self,'Processing is active','Finish or cancel processing before closing. Your current upload or reconstruction is still running.');event.ignore();return
            if self.service.processing.ready:self.service.processing.stop()
        except Exception as error:
            QMessageBox.warning(self,'Processing could not stop',str(error));event.ignore();return
        self.service.stop_event.set(); self.service.shutdown(); self.service.server_close(); event.accept()


if __name__=='__main__':
    if '--self-test' in sys.argv and ('--offline' not in sys.argv or not os.environ.get('ODP_DATA_DIR')
                                     or (DATA.exists() and any(DATA.iterdir()))):
        sys.exit('Use --offline and an empty, isolated ODP_DATA_DIR for a synthetic launch test.')
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app=QApplication(sys.argv); app.setDesktopFileName('opendroneplanner')
    app.setApplicationName('OpenDronePlanner')
    app.setApplicationVersion(VERSION)
    preview=os.environ.get('ODP_PREVIEW')=='1'
    if preview:
        from study import check_preview_folder
        try:
            check_preview_folder(DATA,lock_only=True)
        except (ValueError,OSError) as error:
            QMessageBox.warning(None,'Preview data unavailable',str(error))
            sys.exit(1)
    DATA.mkdir(parents=True,exist_ok=True)
    lock=QLockFile(str(DATA/'desktop.lock'))
    if not lock.tryLock(100):
        QMessageBox.information(None,'OpenDronePlanner','OpenDronePlanner is already open. Select it on the taskbar.'); sys.exit(0)
    try:
        try:
            service=start(offline='--offline' in sys.argv,preview=preview)
        except (ValueError,OSError) as error:
            if preview:
                QMessageBox.warning(None,'Preview data unavailable',str(error))
                sys.exit(1)
            if os.environ.get('ODP_STUDY')!='1' and not (DATA/'study.json').exists():
                raise
            QMessageBox.warning(None,'Study library unavailable',
                f'{error}\n\nKeep Application and Library together in a writable folder. Restore the complete study copy before reopening.')
            sys.exit(1)
        window=Window(service); window.show()
        if '--self-test' in sys.argv:
            from launch_check import LaunchCheck
            check=LaunchCheck(app,window,service,ROOT,DATA,Path(sys.argv[sys.argv.index('--self-test')+1]))
        sys.exit(app.exec())
    finally:
        lock.unlock()
