"""Checks that the comparison cannot fit the prediction to the selected flight."""
import copy,csv,hashlib,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
sys.path.insert(0,str(ROOT/'model/programming'))
from fixed_flight import simulate_fixed


class FixedModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path=ROOT/'model/physics/physics_constants.json'
        cls.raw=cls.path.read_bytes();cls.p=json.loads(cls.raw)

    # Проверяем независимость решателя: запрещаем обычное открытие файлов, проверяем неизменность
    # входного словаря и констант.
    def test_solver_reads_no_telemetry_or_other_file(self):
        original=copy.deepcopy(self.p)
        with patch('builtins.open',side_effect=AssertionError('Solver must not read files')):
            rows,events,_=simulate_fixed(self.p,125,.1)
        self.assertEqual(self.p,original)
        self.assertGreater(rows[-1][0],0)
        self.assertIn('main_parachute_command',[x['event'] for x in events])
        self.assertEqual(self.path.read_bytes(),self.raw)

    # Подставляем ложные времена событий. Апогей и контакт должны находиться самим расчётом, а не
    # этими значениями.
    def test_recorded_events_cannot_drive_model(self):
        p=copy.deepcopy(self.p);p['events_s']={'apogee':1,'retrofire':2,'touchdown':3}
        rows,events,_=simulate_fixed(p,125,.1)
        apex=next(x['t_s'] for x in events if x['event']=='apogee')
        self.assertGreater(apex,200)
        self.assertGreater(rows[-1][0],500)

    # Проверка чувствительности к шагу 0,1/0,05 с, сброса массы до фиксированной капсулы и диапазона
    # долей раскрытия 0…1.
    def test_refined_step_and_capsule_reset(self):
        coarse,events,_=simulate_fixed(self.p,125,.1)
        fine,_,_=simulate_fixed(self.p,125,.05)
        self.assertLess(abs(max(x[1] for x in coarse)-max(x[1] for x in fine)),5)
        self.assertLess(abs(coarse[-1][0]-fine[-1][0]),2)
        separation=next(x['t_s'] for x in events if x['event']=='capsule_separation')
        row=min(coarse,key=lambda x:abs(x[0]-separation))
        self.assertAlmostEqual(row[4],self.p['masses']['capsule_at_separation_kg'],places=4)
        self.assertTrue(all(0<=v<=1 for row in coarse for v in row[7:]))

    # Изменяем копию измеренных высот и скоростей; собственный model.csv должен остаться побайтово
    # одинаковым, а метрики ошибок — измениться. Исходный CSV не трогаем.
    def test_changed_measurements_leave_model_csv_identical(self):
        import compare_flight
        source=compare_flight.select_run('validation-20261213-222303',False)
        with source.open() as f:
            reader=csv.DictReader(f);columns=reader.fieldnames;raw=list(reader)
        with tempfile.TemporaryDirectory(prefix='fixed-flight-check-') as name:
            folder=Path(name);changed=folder/'changed.csv'
            for row in raw:
                row['altitude_m']=str(float(row['altitude_m'])+10000)
                row['vertical_speed_m_s']=str(float(row['vertical_speed_m_s'])*2)
            with changed.open('w',newline='') as f:
                writer=csv.DictWriter(f,fieldnames=columns);writer.writeheader();writer.writerows(raw)
            common=['--constants',str(self.path),'--cutoff','125','--time-offset','1.2999112759953846','--dt','.1']
            a=compare_flight.main([*common,'--run',str(source),'--out',str(folder/'a')])
            b=compare_flight.main([*common,'--run',str(changed),'--out',str(folder/'b')])
            self.assertEqual((folder/'a/model.csv').read_bytes(),(folder/'b/model.csv').read_bytes())
            self.assertEqual(a['model'],b['model'])
            self.assertNotEqual(a['errors']['altitude_m']['rmse'],b['errors']['altitude_m']['rmse'])
            self.assertEqual(self.path.read_bytes(),self.raw)


if __name__=='__main__':unittest.main()
