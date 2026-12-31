"""Run Export in the native Qt shell against synthetic storage only. No USB or Docker."""
import argparse
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ['ODP_LOCAL_MAPS'] = '1'
from qt_compat import QApplication, QTimer, Qt
from desktop import Window
import server
import formats
from transfer import TransferError
from test_controller import SyntheticWindows, SLOT, SECOND, example

SCRIPT = r"""
(() => {
 const state=window.controllerQA={stage:'start'};
 const el=s=>document.querySelector(s);
 const delay=ms=>new Promise(done=>setTimeout(done,ms));
 function expect(good,message){if(!good)throw Error(message);}
 async function until(test){
   for(let i=0;i<180;i++){if(test())return;await delay(75);}
   throw Error('Timed out at '+state.stage+' '+(el('#controller-status')?.textContent||''));
 }
 async function click(selector){
   await until(()=>el(selector)&&!el(selector).matches(':disabled'));
   el(selector).scrollIntoView({block:'nearest'});el(selector).click();await delay(50);
 }
 const read=async name=>(await fetch('/api/'+name,{headers:{'X-ODP-Token':window.ODP_TOKEN}})).json();
 async function shot(name){
   el('#controller-panel').scrollIntoView({block:'start'});
   await delay(300);state.capture=name;await until(()=>!state.capture);
 }
 async function run(){
   const status=await read('status');
   state.pid=status.pid;state.root=status.root;
   expect(location.pathname==='/'&&status.controller==='windows'&&status.maps.locked,'Unexpected app mode');
   const points=JSON.stringify((await read('draft')).points);
   state.stage='route';await until(()=>el('#add-manual'));
   state.stage='open';await click('[data-tab=review]');
   state.stage='jump';await click('#usb-jump');
   expect(el('#send-plan').matches(':disabled')&&el('#restore').matches(':disabled'),'Premature send or restore');
   for(const hint of ['no supported DJI USB device','cannot see its storage',
                     'cannot see the DJI Fly waypoint folder','No matching KMZ']){
     state.stage='empty: '+hint;
     await until(()=>el('#usb-guidance')?.textContent.includes(hint)&&!el('#controller').matches(':disabled'));
     expect(!el('[data-usb-slot]')&&!el('#remember-slot')&&el('#send-plan').matches(':disabled')
            &&el('#restore').matches(':disabled'),'Empty controller scan enabled transfer');
     await click('#controller');
   }
   state.stage='scan';await until(()=>el('[data-usb-slot]'));
   expect(document.querySelectorAll('[data-usb-slot]').length===1,'Expected the baseline flight');
   state.stage='compare';await click('#usb-jump');await until(()=>el('[data-usb-slot] strong'));
   expect(document.querySelectorAll('[data-usb-slot]').length===2,'New flight missing');
   expect(el('[data-usb-slot] strong').parentElement.textContent.includes('22222222'),'Wrong flight marked new');
   await shot('choose');
   state.stage='inspect';await click('[data-usb-slot] strong');await until(()=>el('#remember-slot'));
   expect(el('.usb-summary').textContent.includes('Synthetic placeholder'),'Wrong flight summary');
   const filename='22222222-2222-2222-2222-222222222222.kmz';
   const identifiesSaved=()=>el('#dialog').textContent.includes('Synthetic internal storage')&&
                              el('#dialog').textContent.includes(filename);
   expect(el('.usb-summary').textContent.includes(filename),'Missing full filename');
   expect(/Lat -?[\d.]+, Lon -?[\d.]+/.test(el('.usb-summary').textContent),'Unlabeled first point');
   const route=()=>el('.usb-sketch polyline')?.getAttribute('points');
   const stored=route();
   expect(stored&&stored.split(' ').length===3&&!/NaN|Infinity/.test(stored),'Missing saved flight sketch');
   expect(el('.usb-sketch circle')&&el('.usb-sketch rect'),'Missing first or last point');
   await shot('inspect');
   await click('#remember-slot');await click('#confirm-no');
   expect(!el('#controller-profile'),'Cancel paired a flight');
   state.stage='pair';await click('#remember-slot');
   expect(identifiesSaved(),'Wrong flight on pairing');
   await click('#confirm-yes');
   await until(()=>el('#controller-profile'));
   state.stage='profile';await click('#controller-profile');
   await until(()=>el('#send-plan')&&!el('#send-plan').matches(':disabled'));
   expect(JSON.stringify((await read('draft')).points)===points,'Loading profile changed route');
   expect(route()===stored,'Loading a profile replaced the saved flight sketch');
   await shot('remembered');
   state.stage='cancel';await click('#send-plan');
   expect(identifiesSaved(),'Wrong confirmation target');
   await click('#confirm-no');
   expect(el('#restore').matches(':disabled'),'Cancelling wrote to the controller');
   state.stage='send';await click('#send-plan');await click('#confirm-yes');
   await until(()=>el('#controller-status')?.textContent.includes('follow-up scan failed'));
   expect(el('#controller-status').textContent.includes('KMZ copy verified'),'No verification message');
   expect(!el('.usb-summary')&&el('#send-plan').matches(':disabled')&&el('#restore').matches(':disabled'),
          'Failed scan left a stale selection');
   state.stage='reconnect';await click('#usb-jump');
   await until(()=>el('#restore')&&!el('#restore').matches(':disabled'));
   expect(el('.usb-summary').textContent.includes('Synthetic planned'),'New flight not displayed');
   expect(route()&&route()!==stored,'Old route sketch after verified replacement');
   await shot('verified');
   state.stage='restore';await click('#restore');
   expect(identifiesSaved(),'Wrong flight on restore');
   await click('#confirm-yes');
   await until(()=>el('#controller-status')?.textContent.includes('restored'));
   expect(el('.usb-summary').textContent.includes('Synthetic placeholder'),'Restored wrong flight');
   expect(route()===stored,'Original sketch missing after restore');
   state.stage='reset';await click('#reset-slot');await click('#confirm-yes');
   await until(()=>el('#controller-status')?.textContent.includes('forgotten'));
   expect(el('#send-plan').matches(':disabled')&&!el('.usb-summary'),'Choice is still active');
   state.stage='passed';
 }
 run().catch(e=>{state.error=e.message});
})();
"""


class Device(SyntheticWindows):
    def __init__(self):
        super().__init__()
        self.empty_scans = iter(('no-device', 'no-storage', 'no-folder', 'no-flight'))
        self.disconnected = False
        self.placeholder = self.files[SLOT]
        self.files[SLOT] = formats.export_kmz(example('Synthetic other flight'))

    def _run(self, mode, body=b''):
        if mode != 'discover':
            return super()._run(mode, body)
        reason = next(self.empty_scans, None)
        if reason:
            return json.dumps({'empty': reason}).encode()
        if self.writes and not self.disconnected:
            self.disconnected = True
            raise TransferError('Synthetic disconnect after verification')
        # Simulate saving one additional placeholder between checks.
        entries = super()._run(mode, body)
        self.files.setdefault(SECOND, self.placeholder)
        return entries


def check(output):
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication([])
    device = Device()
    untouched = device.files[SLOT]
    with tempfile.TemporaryDirectory(prefix='odp-synthetic-controller-') as directory:
        root = Path(directory)
        mission = example('Synthetic planned')
        mission['points'][1]['lon'] += .0003
        mission['profile'] = None
        (root/'draft.json').write_text(json.dumps(mission), encoding='utf-8')
        with patch('desktop.DATA', root), patch.object(server, 'DATA', root), \
             patch.object(server, 'TRANSFER_DATA', root/'usb'), \
             patch('controller.transport', return_value=device), patch('controller.support', return_value='windows'):
            service = server.start()
            port = service.server_port
            window = Window(service)
            window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
            window.show()
            timer = QTimer()
            state = {}
            def update(raw):
                report = json.loads(raw or 'null')
                if not report or state.get('done'):
                    return
                if report.get('stage') != state.get('stage'):
                    print(report.get('stage'), flush=True)
                state.update(report)
                if report.get('capture'):
                    name = report['capture']
                    if output and name in ('choose', 'inspect', 'remembered', 'verified'):
                        output.mkdir(parents=True, exist_ok=True)
                        if not window.grab().save(str(output / ('synthetic-' + name + '.png'))):
                            state['error'] = 'Screenshot failed'
                    window.page.runJavaScript('window.controllerQA.capture=null')
                if state.get('error') or state.get('stage') == 'passed':
                    state['done'] = True
                    app.quit()
            def poll():
                window.page.runJavaScript('JSON.stringify(window.controllerQA||null)', update)
            def loaded(ok):
                if ok:
                    window.page.runJavaScript(SCRIPT)
                    timer.start(100)
                else:
                    update('{"error":"Root load failed"}')
            timer.timeout.connect(poll)
            window.page.loadFinished.connect(loaded)
            QTimer.singleShot(90000, app.quit)
            try:
                app.exec()
            finally:
                timer.stop()
                window.close()
                window.deleteLater()
                app.processEvents()
                if hasattr(app, 'shutdown'):
                    app.shutdown()
            if state.get('stage') != 'passed' or state.get('error'):
                raise RuntimeError(str(state))
            assert state['pid'] == os.getpid() and Path(state['root']).resolve() == ROOT
            assert [(mode, slot) for mode, slot, *_ in device.writes] == [('replace', SECOND), ('recover', SECOND)]
            assert device.files == {SLOT: untouched, SECOND: device.placeholder}
            assert len(list((root/'usb/backups').glob('*/original.kmz'))) == 1
            with socket.socket() as sock:
                sock.settimeout(2)
                assert sock.connect_ex(('127.0.0.1',port)) != 0
    print('PASS: synthetic native controller workflow, correct root and PID, exact target, backup, restore and port closure.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence-dir', type=Path)
    check(parser.parse_args().evidence_dir)
