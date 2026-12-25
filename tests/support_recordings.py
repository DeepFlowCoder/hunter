"""Helpers and fixtures of test_recordings.py that other test files share; imported from here, never from the test file."""
import io
from pathlib import Path
from tooling import recordings as rec
from tests.support_discover import TODAY


def segments():
    return [dict(start=0,end=10,speaker='otra',text='Mira Vale at Northstar Labs asks: Tell me about capacity planning?'),
            dict(start=10,end=150,speaker='yo',text='At Northstar Labs I built capacity planning and reduced waiting by 12%.'),
            dict(start=150,end=160,speaker='otra',text='Describe a conflict with Sol Reed?'),
            dict(start=160,end=210,speaker='yo',text='I listened and explained my action.')]


def intake(row, data=b'synthetic audio only', day=TODAY, round_name='technical'):
    return rec.receive(row,io.BytesIO(data),len(data),'.m4a',day,round_name,TODAY)


def ready(prepared):
    _,row,_ = prepared
    session=intake(row)
    rec.save_segments(row,session,segments())
    rec.evaluate(row,session)
    return row,session


COHERE_JSON=Path(__file__).parent/'fixtures'/'transcripcion'/'cohere_nano_dos_turnos.json'


def raw_upload(browser,path,data,csrf=None,**headers):
    import http.client
    connection=http.client.HTTPConnection('127.0.0.1',browser.port,timeout=10)
    values={'Cookie':browser.cookie,'Content-Type':'application/octet-stream',**headers}
    if csrf: values['X-CSRF-Token']=csrf
    connection.request('POST',path,body=data,headers=values)
    result=connection.getresponse()
    status,body=result.status,result.read().decode()
    connection.close()
    return status,body
