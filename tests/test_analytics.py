"""Deterministic numerical / privacy / plotting regression tests (no patient data)."""
import math
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import csv
from xml.etree import ElementTree as ET
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import matplotlib
matplotlib.use("Agg")
from matplotlib.backends.backend_agg import FigureCanvasAgg
import numpy as np

from metis_csv_explorer_deid import (Deidentifier, age_value, audit_rows, field_policy,
                                    label, safe_numeric, sanitize_text, write_xlsx)
from metis_analytics import (AnalyticsData, ChartBuilder, PLOTS, SUMMARY_HEADERS,
                             correlation, family, numeric_vector, ranks, summary)
from metis_graphs import GraphPanel


def dataset(n=80):
    headers = ["Patient_ID", "Patient_BirthDate", "StudyInstanceUID",
               "DICOM_ProtocolName", "Image_StationName", "DICOM_Patient_Age",
               "DICOM_Patient_Sex", "DICOM_BodyPartExamined",
               "DICOM_ManufacturerModelName", "DICOM_ConvolutionKernel",
               "RDSR_CTDIvol", "DICOM_CTDIvol", "RDSR_DLP",
               "SIZE_AverageWaterEquivalentDiameter_IMAGE", "DICOM_Patient_Weight",
               "IQ_AverageGlobalNoiseIndex", "IQ_MTFf10", "IQ_dPrime",
               "DICOM_KVP", "DICOM_XRayTubeCurrent", "DICOM_SliceThickness",
               "RDSR_Pitch", "RDSR_ScanLength", "ORGAN_DOSE_Lungs",
               "ORGAN_DOSE_Heart", "ORGAN_DOSE_Equivalent Dose",
               "IQ_WaterEquivalentDiameterProfile", "IQ_MTFf10_std", "UnknownPrivateField"]
    rows = []
    for i in range(n):
        dose = 2 + i * .2
        row = dict.fromkeys(headers, "")
        row.update({"Patient_ID": "DO-NOT-EXPORT-"+str(i), "Patient_BirthDate": "19800101",
                    "StudyInstanceUID": "1.2.3.4."+str(i), "DICOM_ProtocolName": "PRIVATE-PROTOCOL",
                    "Image_StationName": "PRIVATE-STATION", "DICOM_Patient_Age": f"{20+i%60:03d}Y",
                    "DICOM_Patient_Sex": "F" if i%2 else "M", "DICOM_BodyPartExamined": "CHEST" if i%3 else "ABDOMEN",
                    "DICOM_ManufacturerModelName": "MODEL-A" if i%3 else "MODEL-B",
                    "DICOM_ConvolutionKernel": "SOFT", "RDSR_CTDIvol": str(dose),
                    "DICOM_CTDIvol": str(dose+1), "RDSR_DLP": str(dose*30),
                    "SIZE_AverageWaterEquivalentDiameter_IMAGE": str(18+i*.12),
                    "DICOM_Patient_Weight": str(50+i*.5), "IQ_AverageGlobalNoiseIndex": str(8+20/dose),
                    "IQ_MTFf10": str(.6+i*.001) if i%7 else "NaN", "IQ_dPrime": str(1+i*.02),
                    "DICOM_KVP": "120" if i%4 else "100", "DICOM_XRayTubeCurrent": str(50+i*2),
                    "DICOM_SliceThickness": "1.25" if i%3 else "2.5", "RDSR_Pitch":"1",
                    "RDSR_ScanLength":"30", "ORGAN_DOSE_Lungs":str(dose*.8),
                    "ORGAN_DOSE_Heart":str(dose*.7), "ORGAN_DOSE_Equivalent Dose":"0.1",
                    "IQ_WaterEquivalentDiameterProfile": f"[{18+i*.1}, {20+i*.1}, {22+i*.1}]",
                    "UnknownPrivateField":"NEVER-APPEAR"})
        rows.append(row)
    return {"kind":"CT_IQ_Dose_Size", "name":"SYNTHETIC.csv", "headers":headers, "rows":rows}


def model(d=None, reducer="Exclude vector cells"):
    return AnalyticsData.from_dataset(d or dataset(), field_policy, safe_numeric,
            sanitize_text, age_value, label, reducer=reducer)


class NumericalTests(unittest.TestCase):
    def test_summary_known_values_and_missing(self):
        result = summary([1,2,3,4,5,math.nan,math.inf])
        self.assertEqual(len(result)+1,len(SUMMARY_HEADERS))
        self.assertEqual(result[:4],[7,5,2,5])
        self.assertAlmostEqual(result[4],3)
        self.assertAlmostEqual(result[5],math.sqrt(2.5))
        self.assertEqual(result[8:11],[2,3,4])
        self.assertEqual(result[-1],0)
        self.assertEqual(summary([1,1,1,1,100])[-1],1)
        self.assertEqual(summary([0,0,0])[4],0)
        self.assertTrue(math.isnan(summary([0,0,0])[-2]))

    def test_empty_and_singleton(self):
        result=summary([math.nan])
        self.assertEqual(result[:4],[1,0,1,0])
        self.assertTrue(math.isnan(result[4]))
        self.assertTrue(math.isnan(summary([5])[5]))

    def test_spearman_ties_and_pairwise_counts(self):
        np.testing.assert_array_equal(ranks([4,1,2,2]),[4,1,2.5,2.5])
        c,n=correlation(np.array([1.,2.,2.,4.,math.nan]),np.array([2.,3.,3.,9.,1.]),"Spearman")
        self.assertAlmostEqual(c,1);self.assertEqual(n,4)
        c,n=correlation(np.ones(4),np.arange(4.))
        self.assertTrue(math.isnan(c));self.assertEqual(n,4)
        c,n=correlation(np.array([1.,math.nan,3]),np.array([1.,2,3]))
        self.assertTrue(math.isnan(c));self.assertEqual(n,2)

    def test_strict_vectors(self):
        for text in ["[1,2,nan]","[1,2,inf]","[1,2,evil]","1e, 3", "[[1,2],[3,4]]", "__import__('os')", "1"]:
            self.assertIsNone(numeric_vector(text),text)
        np.testing.assert_array_equal(numeric_vector("[1, 2, -3e-1]"),[1,2,-.3])

    def test_privacy_snapshot_and_ages(self):
        d=dataset(5);d['rows'][0]['DICOM_Patient_Age']='095Y'
        m=model(d)
        for f in ["Patient_ID","StudyInstanceUID","Patient_BirthDate","DICOM_ProtocolName","Image_StationName","UnknownPrivateField"]:
            self.assertNotIn(f,m.numeric);self.assertNotIn(f,m.categorical);self.assertNotIn(f,m.labels)
        self.assertNotIn('DO-NOT-EXPORT',str(m))
        self.assertEqual(m.rows,[None]*5)
        self.assertTrue(math.isnan(m.numeric['DICOM_Patient_Age'][0]))
        self.assertEqual(m.numeric['DICOM_Patient_Age'][1],21)

    def test_vectors_explicit_not_flattened(self):
        m=model();self.assertNotIn('IQ_WaterEquivalentDiameterProfile',m.fields)
        self.assertIn('IQ_WaterEquivalentDiameterProfile',m.vectors)
        mm=model(reducer='Mean per row')
        self.assertEqual(mm.numeric['IQ_WaterEquivalentDiameterProfile'][0],20)
        self.assertEqual(len(mm.numeric['IQ_WaterEquivalentDiameterProfile']),80)

    def test_category_range_and_table_search(self):
        m=model()
        selected=m.filter_indices([0,1,2,3,4,5],"DICOM_Patient_Sex","F","RDSR_CTDIvol","2.2","2.7")
        np.testing.assert_array_equal(selected,[1,3])
        for lo,hi in [('x','4'),('5','4')]:
            with self.assertRaises(ValueError): m.filter_indices(range_field='RDSR_CTDIvol',lower=lo,upper=hi)

    def test_deid_output_regression(self):
        d=dataset(5);engine=Deidentifier()
        heads,rows=engine.transform(d['headers'],d['rows'])
        self.assertEqual(audit_rows(d['headers'],heads,rows),[])
        self.assertNotIn('Patient_BirthDate',heads)
        self.assertNotIn('DICOM_ProtocolName',heads)
        self.assertTrue(rows[0][heads.index('StudyInstanceUID')].startswith('2.25.'))
        m=model({'headers':heads,'rows':[dict(zip(heads,r)) for r in rows],'kind':'CTIQ'})
        self.assertNotIn('Patient_ID',m.numeric)
        self.assertEqual(len(m.rows),5)


class PlotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m=model();cls.idx=cls.m.filter_indices()

    def test_all_29_charts_render_and_tables_rectangular(self):
        m=self.m
        fields=[m.best('ctdi'),m.best('wed'),m.best('noise'),m.best('dlp')]
        for kind in PLOTS:
            with self.subTest(kind=kind):
                result=ChartBuilder(m,self.idx).build(kind,x='IQ_WaterEquivalentDiameterProfile' if kind=='Vector profiles' else m.best('wed'),
                    y=m.best('ctdi'),group=m.cat('sex'),category_y=m.cat('body'),fields=fields,same_units=True)
                FigureCanvasAgg(result.figure).draw()
                self.assertTrue(result.headers)
                self.assertTrue(result.rows)
                self.assertTrue(all(len(row)==len(result.headers) for row in result.rows))
                self.assertNotIn('DO-NOT-EXPORT',str(result.rows)+str(result.notes))
                result.figure.clear()

    def test_agreement_known_bias_and_guards(self):
        result=ChartBuilder(self.m,self.idx).build('Bland-Altman agreement',x='RDSR_CTDIvol',y='DICOM_CTDIvol',same_units=True)
        np.testing.assert_allclose([r[-1] for r in result.rows],1)
        self.assertTrue(any('bias=1' in n for n in result.notes))
        self.assertTrue(any('LoA=[1, 1]' in n for n in result.notes))
        with self.assertRaises(ValueError):ChartBuilder(self.m,self.idx).build('Bland-Altman agreement',x='RDSR_CTDIvol',y='DICOM_CTDIvol')

    def test_sampling_preserves_full_statistics(self):
        m=model(dataset(500))
        result=ChartBuilder(m,m.filter_indices(),max_points=50).build('Scatter + regression',x='RDSR_CTDIvol',y='RDSR_DLP')
        self.assertEqual(len(result.rows),500)
        self.assertEqual(len(result.figure.axes[0].collections[0].get_offsets()),50)
        self.assertTrue(any('slope=30' in n for n in result.notes))
        grouped=ChartBuilder(m,m.filter_indices(),max_points=50).build('Scatter + regression',x='RDSR_CTDIvol',y='RDSR_DLP',group='DICOM_Patient_Sex')
        self.assertEqual(sum(len(c.get_offsets()) for c in grouped.figure.axes[0].collections),50)

    def test_missing_fields_constant_and_log_guards(self):
        m=self.m
        result=ChartBuilder(m,self.idx).build('Missingness by field',fields=['IQ_MTFf10_std'])
        self.assertEqual(result.rows[0][2],80)
        result=ChartBuilder(m,self.idx).build('Correlation heatmap',fields=['RDSR_Pitch','RDSR_CTDIvol'])
        self.assertEqual(result.rows[1][2],'')
        with self.assertRaises(ValueError):ChartBuilder(m,[]).build('Histogram',x='RDSR_CTDIvol')
        with self.assertRaises(ValueError):ChartBuilder(m,self.idx).build('Histogram',x='IQ_MTFf10_std')
        d=dataset(3);d['rows'][0]['RDSR_CTDIvol']='0';d['rows'][1]['RDSR_CTDIvol']='-1'
        mm=model(d)
        with self.assertRaises(ValueError):ChartBuilder(mm,mm.filter_indices(),log_x=True).build('Histogram',x='RDSR_CTDIvol')

    def test_organ_excludes_equivalent_dose_and_profiles_keep_length(self):
        result=ChartBuilder(self.m,self.idx).build('Organ-dose summary')
        self.assertEqual(len(result.rows),2)
        self.assertNotIn('Equivalent',str(result.rows))
        result=ChartBuilder(self.m,self.idx).build('Vector profiles',x='IQ_WaterEquivalentDiameterProfile')
        self.assertEqual(len(result.rows),3)
        self.assertEqual(result.rows[0][1],80)

    def test_pair_positions_preserve_missing_gaps(self):
        d=dataset(5);d['rows'][1]['RDSR_CTDIvol']=''
        m=model(d)
        result=ChartBuilder(m,m.filter_indices()).build('Scatter + regression',x='RDSR_CTDIvol',y='RDSR_DLP')
        self.assertEqual([r[0] for r in result.rows],[1,3,4,5])


class ExportTests(unittest.TestCase):
    def test_graph_csv_formula_protection_and_blanks(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'plot.csv'
            GraphPanel._write_csv(None,path,['Category','Value'],[['=unsafe',-2.5],['safe',math.nan]])
            with path.open(encoding='utf-8-sig',newline='') as f: rows=list(csv.reader(f))
            self.assertEqual(rows[1],["'=unsafe",'-2.5'])
            self.assertEqual(rows[2],['safe',''])

    def test_statistics_xlsx_is_valid_and_identifier_free(self):
        m=model()
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'statistics.xlsx'
            write_xlsx(path,[('Statistics',SUMMARY_HEADERS,m.statistics(m.filter_indices()))])
            with ZipFile(path) as z:
                text=[]
                for name in z.namelist():
                    if name.endswith('.xml'):
                        payload=z.read(name);ET.fromstring(payload);text.append(payload.decode())
                exported=''.join(text)
                for raw in ['DO-NOT-EXPORT','PRIVATE-PROTOCOL','19800101','1.2.3.4.','NEVER-APPEAR']:
                    self.assertNotIn(raw,exported)
                self.assertIn('RDSR_CTDIvol',exported)

    def test_pdf_report_handler_writes_multiple_pages(self):
        m=model();idx=m.filter_indices()
        fake=SimpleNamespace(model=m,cohort=lambda:idx,
              selected_fields=lambda:[m.best(t) for t in ['ctdi','wed','noise','dlp']],
              _metadata=lambda _: [['Dataset type',m.kind],['Selected rows',len(idx)]],
              _builder=lambda indices,default_options=False:ChartBuilder(m,indices),
              app=SimpleNamespace(config=lambda **kw:None, update_idletasks=lambda:None,
                                  status=SimpleNamespace(set=lambda s:None)))
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'report.pdf'
            with patch('metis_graphs.filedialog.asksaveasfilename',return_value=str(path)), \
                 patch('metis_graphs.messagebox.showerror') as error:
                GraphPanel.save_report(fake)
                error.assert_not_called()
            data=path.read_bytes()
            self.assertTrue(data.startswith(b'%PDF-'))
            self.assertGreater(data.count(b'/Type /Page'),10)


if __name__ == '__main__':
    unittest.main()
