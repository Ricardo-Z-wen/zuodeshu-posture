"""No camera. Exercise all ten segments in an isolated temporary folder."""
import os
os.environ['QT_QPA_PLATFORM']='offscreen'
import tempfile
from pathlib import Path
import csv
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage
import study
from study_v4 import analyze
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest


def main(validation=False):
    a=QApplication([])
    a.setStyle('Fusion')
    with (tempfile.TemporaryDirectory() as tmp,
          patch.object(study,'ROOT',Path(tmp)/'comparison-v4'),
          patch.object(study.Camera,'start'),
          patch.object(study,'time') as clock):
        clock.monotonic.return_value=100.0
        w=study.Study(validation)
        number=104 if validation else 6
        assert w.person.value()==number
        w.show(); a.processEvents()
        w.grab().save(str(Path(__file__).parent/'data'/('validation-preview.png' if validation else 'study-preview.png')))
        w.collect.click()
        w.sample(QImage(4,4,QImage.Format.Format_RGB888),(0,0,0,.5),0)
        QTest.keyClick(w,Qt.Key.Key_Space)
        for n in range(81): w.sample(None,(6 if n>=60 else 0,0,0,.5),w.start+n/10)
        assert w.phase=='ready' and '前后变化' in w.prompt.text()
        QTest.keyClick(w,Qt.Key.Key_Space)
        for n in range(81): w.sample(None,(0,0,0,.5),w.start+n/10)
        assert w.phase=='prepare'
        for i in range(10):
            QTest.keyClick(w,Qt.Key.Key_Space)
            t=w.start+3
            for n in range(81): w.sample(None,(15,0,0,.5) if i==0 else (0,0,0,.5),t+n/10)
            assert w.phase=='review' and not w.next.isEnabled()
            if i==0:
                for key in '123': QTest.keyClick(w,key)
                assert all(b.isChecked() for b in w.boxes[:3])
                QTest.keyClick(w,'4')
                assert not any(b.isChecked() for b in w.boxes[:3])
            QTest.keyClick(w,'1' if i==0 else '4')
            assert w.boxes[0 if i==0 else -1].text() in w.info.text()
            QTest.keyClick(w,Qt.Key.Key_Space)
        assert w.phase=='idle'
        assert w.person.value()==number+1
        w.person.setValue(number); w.collect.click()
        assert w.phase=='idle'
        analyze(w.folder())
        with (w.folder()/'逐段结果.csv').open(encoding='utf-8-sig') as f:
            rows=list(csv.reader(f))
            assert len(rows)==11
            if validation:
                assert {r[3] for r in rows[1:]}=={'E'}
                assert all(float(r[8])==4 for r in rows[1:] if r[3]=='E')
                assert '低头／驼背' in (w.folder()/'实验报告.html').read_text(encoding='utf8')
        assert (w.folder()/'实验报告.html').exists()
        assert not (study.ROOT/'formal').exists()
        w.close()
    print('Study workflow OK')


if __name__=='__main__':
    import sys
    main('--validation' in sys.argv)
