import io
import json
from pathlib import Path
from types import SimpleNamespace
import urllib.error
import urllib.parse

import pytest

from tooling import bank, interview_coach as coach, providers, recordings as rec, retro_watch, second_reader as sr
from tests.test_discover import env, TODAY  # noqa: F401
from tests.test_documents import prepared  # noqa: F401
from tests.test_app import running, _key  # noqa: F401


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


def test_role_intake_dedup_local_transcription_and_preserved_corrections(prepared):
    _,row,_=prepared
    session=intake(row)
    assert intake(row)==session
    assert len(rec.sessions(row))==1
    assert rec.audio_path(rec.load(row,session)).read_bytes()==b'synthetic audio only'
    calls=[]
    def transcriber(path):
        calls.append(path)
        return segments()
    assert rec.transcribe(row,session,transcriber)
    assert not rec.transcribe(row,session,lambda _:pytest.fail('never overwrite human text'))
    assert len(calls)==1
    old=rec.revision(row,session)
    edited=segments()
    edited[1]['text']='A corrected synthetic answer.'
    rec.save_segments(row,session,edited,expected=old)
    with pytest.raises(ValueError,match='cambió'):
        rec.save_segments(row,session,segments(),expected=old)
    assert 'corrected' in rec.file(row,session,'transcripcion.md').read_text()
    with pytest.raises(ValueError):
        rec.load({**row,'key':'other-role'},session)
    with pytest.raises(ValueError):
        rec.file(row,'../../outside','secret')


def test_invalid_intake_partial_upload_and_symlink_escape(prepared,tmp_path):
    _,row,_=prepared
    for data,size,ext,date in [(b'x',1,'.exe',TODAY),(b'',4,'.wav',TODAY),(b'x',rec.MAX_AUDIO+1,'.wav',TODAY),(b'x',1,'.wav','2099-01-01')]:
        with pytest.raises(ValueError):
            rec.receive(row,io.BytesIO(data),size,ext,date,'round',TODAY)
    assert not list(Path(retro_watch.REC).rglob('.upload-*'))
    folder=Path(retro_watch.REC)/'Fictional'
    folder.rmdir()
    outside=tmp_path/'outside'
    outside.mkdir()
    folder.symlink_to(outside)
    with pytest.raises(ValueError): intake(row)
    assert not list(outside.iterdir())


COHERE_JSON=Path(__file__).parent/'fixtures'/'transcripcion'/'cohere_nano_dos_turnos.json'


def model_folder(tmp_path):
    model=tmp_path/'models'/'cohere-transcribe-2.0-8bit'
    model.mkdir(parents=True)
    (model/'config.json').write_text('{}')
    return model


def test_missing_local_dependency_and_local_model_folder_no_download(prepared,tmp_path,monkeypatch):
    _,row,_=prepared
    session=intake(row)
    monkeypatch.setattr(rec.shutil,'which',lambda *_,**__:None)
    with pytest.raises(ValueError,match='pendiente de instalar'):
        rec.transcribe(row,session)
    assert rec.transcript(row,session) is None and rec.audio_path(rec.load(row,session)).is_file()
    model=model_folder(tmp_path)
    monkeypatch.setenv('INTERVIEW_TRANSCRIBE_MODEL',str(model))
    monkeypatch.setenv('INTERVIEW_TRANSCRIBE_PYTHON','/fake/python')
    monkeypatch.setattr(rec.shutil,'which',lambda name,path=None:'/fake/'+name.lstrip('/').split('/')[-1])
    calls=[]
    def runner(args,**kwargs):
        calls.append((args,kwargs))
        target=Path(args[args.index('--output-path')+1]+'.json')
        target.write_text(COHERE_JSON.read_text(encoding='utf-8'),encoding='utf-8')
        return SimpleNamespace(returncode=0)
    output=rec.local_transcribe(rec.audio_path(rec.load(row,session)),runner)
    args,kwargs=calls[0]
    assert args[args.index('--model')+1]==str(model.resolve()) and 'word_timestamps' in args[args.index('--gen-kwargs')+1]
    assert kwargs['env']['HF_HUB_OFFLINE']=='1'
    # Two turns in the audio, separated by a 1.8 s silence, come out as two segments.
    assert [s['text'] for s in output]==['Cuéntame sobre tu experiencia con proyectos de datos.',
                                         'Trabajé tres años en planeación de capacidad y reduje los retrasos.']
    assert output[0]['end']==3.19 and output[1]['start']==4.98 and {s['speaker'] for s in output}=={'?'}
    rec.save_segments(row,session,output)


def test_segments_break_at_pauses_of_half_a_second_and_fall_back_without_word_times():
    word=lambda text,start,end:{'word':text,'start':start,'end':end}
    words=[word('uno',0.0,0.4),word('dos',0.89,1.2),word('tres',1.7,2.0)]
    out=rec.group_words({'segments':[{'text':'uno dos tres','start':0.0,'end':2.0,'words':words}]})
    assert [(s['text'],s['start'],s['end']) for s in out]==[('uno dos',0.0,1.2),('tres',1.7,2.0)]
    plain=rec.group_words({'segments':[{'text':' Hola. ','start':0.0,'end':2.0},{'text':'','start':2.0,'end':3.0}]})
    assert plain==[{'start':0.0,'end':2.0,'speaker':'?','text':'Hola.'}]


def test_transcriber_defaults_to_the_repo_local_env_and_the_env_var_wins(tmp_path,monkeypatch):
    monkeypatch.setattr(rec.discover,'ROOT',str(tmp_path))
    monkeypatch.delenv('INTERVIEW_DATA_DIR',raising=False)  # the suite points it at a scratch folder; test the repo fallback
    monkeypatch.delenv('INTERVIEW_TRANSCRIBE_PYTHON',raising=False)
    monkeypatch.delenv('INTERVIEW_TRANSCRIBE_MODEL',raising=False)
    real_which=rec.shutil.which
    monkeypatch.setattr(rec.shutil,'which',lambda name,path=None:'/fake/ffmpeg' if name=='ffmpeg' else real_which(name,path=''))
    model=tmp_path/'data'/'models'/'cohere-transcribe-2.0-8bit'
    model.mkdir(parents=True)
    with pytest.raises(ValueError,match='pendiente de instalar'):
        rec.dependencies()
    (model/'config.json').write_text('{}')
    with pytest.raises(ValueError,match='pendiente de instalar'):
        rec.dependencies()
    local=tmp_path/'data'/'transcription-env'/'bin'/'python'
    local.parent.mkdir(parents=True)
    local.write_text('#!/bin/sh\nexit 0\n')
    local.chmod(0o755)
    assert rec.dependencies()==(str(local),model.resolve())
    other=tmp_path/'other-python'
    other.write_text('#!/bin/sh\nexit 0\n')
    other.chmod(0o755)
    monkeypatch.setenv('INTERVIEW_TRANSCRIBE_PYTHON',str(other))
    assert rec.dependencies()[0]==str(other)


def test_metrics_bank_growth_debrief_and_feedback_invalidation(prepared,monkeypatch):
    _,row,_=prepared
    story=bank.candidate('story','Capacity planning','Situation: synthetic\nAction: planning\nResult: reduced delays',tags=['datos'])
    question=bank.candidate('question',segments()[0]['text'])
    bank.accept([story,question],{story['id'],question['id']})
    session=intake(row)
    data=segments()
    data[0]['speaker']='?'
    rec.save_segments(row,session,data)
    with pytest.raises(ValueError,match='Confirma tu voz'):
        rec.evaluate(row,session)
    rec.save_segments(row,session,segments())
    note=dict(saved_on=TODAY,mood='Bien',question='Datos y planeación',weakness='Respuesta muy larga',next_step='next')
    monkeypatch.setattr(rec.interviews,'records',lambda _: [note,{**note,'saved_on':'2099-01-01','weakness':'SQL en vivo'}])
    result=rec.evaluate(row,session)
    assert result['talk_ratio']==90 and result['average_answer']==95
    assert result['results']==1 and result['numbers']==1 and result['answers']==2
    assert result['questions'][0]['bank_id']==question['id']
    assert result['questions'][0]['story_id']==story['id']
    assert result['debrief']==note and 'cierra' in ' '.join(result['next']).lower()
    assert len([r for r in bank.library() if r['kind']=='question'])==2
    assert any(r.get('company')==row['company'] for r in bank.library())
    assert rec.next_lessons(row)==result['next']
    assert rec.file(row,session,'resumen.md').exists()
    changed=segments()
    changed[1]['text']='Corrected after evaluation.'
    rec.save_segments(row,session,changed)
    assert rec.feedback(row,session) is None and rec.next_lessons(row)==[]


def test_watched_text_attachment_and_retention_preserve_originals(prepared):
    _,row,_=prepared
    original=Path(retro_watch.REC)/'Fictional'/'2026-11-30_screen.txt'
    original.parent.mkdir(parents=True)
    original.write_text('otra: Describe a failure?\nyo: I explained the result.')
    session=rec.attach(row,'Fictional/'+original.name,TODAY,'screen')
    assert rec.attach(row,'Fictional/'+original.name,TODAY,'screen')==session
    result=rec.evaluate(row,session)
    assert result['talk_ratio'] is None and result['average_answer'] is None
    uploaded=intake(row)
    rec.cleanup(row,'2099-01-01')  # never delete the only interview record
    assert rec.audio_path(rec.load(row,uploaded)).is_file()
    rec.save_segments(row,uploaded,segments())
    rec.cleanup(row,'2099-01-01')
    assert not rec.audio_path(rec.load(row,uploaded)).exists()
    assert rec.file(row,uploaded,'transcripcion.md').exists() and original.exists()
    assert rec.load(row,uploaded)['audio_deleted']
    with pytest.raises(ValueError): rec.attach(row,'../outside.m4a',TODAY,'screen')


def test_retro_receipts_are_exact_per_round_role_and_transcript_revision(prepared,monkeypatch):
    _,row,_=prepared
    monkeypatch.setattr(retro_watch,'MIN_WORDS',1)
    first=intake(row,round_name='screen')
    second=intake(row,round_name='technical')
    rec.save_segments(row,first,segments())
    rec.save_segments(row,second,segments())
    rec.evaluate(row,first)
    pending=retro_watch.scan()['ready']
    assert len(pending)==1 and second in pending[0]['path']
    changed=segments()
    changed[1]['text']='New answer after editing.'
    rec.save_segments(row,first,changed)
    assert len(retro_watch.scan()['ready'])==2


def test_redaction_covers_all_context_before_key_read_or_mocked_api(prepared,monkeypatch,stub_credential_store):
    row,session=ready(prepared)
    story=bank.candidate('story','Mira Vale at Northstar Labs','Customer result with Sol Reed.',tags=['datos'])
    bank.accept([story],{story['id']})
    names=lambda _:['Mira Vale','Sol Reed','Northstar Labs']
    snapshot=coach.preview(row,session,['Mira','Northstar'],detector=names)
    for name in ['Mira','Vale','Northstar','Sol','Reed',row['company']]:
        assert name not in snapshot['text']
    assert 'TRANSCRIPCIÓN' in snapshot['text'] and 'REQUISITOS' in snapshot['text'] and 'BANCO' in snapshot['text']
    store=rec.gmail_alerts.Keychain(service=rec.KEYCHAIN_SERVICE)
    store.set(rec.KEYCHAIN_ACCOUNT,'synthetic-test-credential')
    before=len(stub_credential_store.calls())
    with pytest.raises(ValueError,match='confirma'):
        coach.coach(row,session,snapshot,False,keychain=store)
    assert len(stub_credential_store.calls())==before
    calls=[]
    def api(text,key,**kwargs):
        kwargs["usage"].update(input_tokens=11, output_tokens=7)
        calls.append((text,key))
        return 'Practica respuestas breves. <script>untrusted</script>'
    coach.coach(row,session,snapshot,True,keychain=store,api=api)
    assert calls==[(snapshot['text'],'synthetic-test-credential')]
    assert 'Practica' in rec.next_lessons(row)[-1]
    assert rec.file(row,session,'coaching.md').exists()
    changed=segments()
    changed[1]['text']='Changed after the approved preview.'
    rec.save_segments(row,session,changed)
    with pytest.raises(ValueError): coach.coach(row,session,snapshot,True,keychain=store,api=api)
    assert len(calls)==1


def test_coaching_with_deepseek_chosen_sends_the_reviewed_text_and_saves_the_feedback(prepared,stub_credential_store):
    # Every send with DeepSeek chosen for «Revisar entrevistas» failed as an invalid answer and saved nothing:
    # coaching left its instructions to call_api's default, and DeepSeek's transport has none.
    row,session=ready(prepared)
    sr.set_selection('coaching','deepseek','deepseek-flash')
    providers.save_key('deepseek','sk-sintetica-123')
    snapshot=coach.preview(row,session,[],detector=lambda _:[])
    sent=[]
    def opener(request,timeout):
        sent.append((request.full_url,dict(request.header_items()).get('Authorization'),json.loads(request.data)))
        return io.BytesIO(json.dumps({'choices':[{'finish_reason':'stop','message':{'content':'Practica respuestas breves.'}}],
                                      'usage':{'prompt_tokens':640,'completion_tokens':9}}).encode())
    answer=coach.coach(row,session,snapshot,True,api=lambda text,key,**kw: providers.call(text,key,opener,**kw))
    assert sent==[('https://api.deepseek.com/chat/completions','Bearer sk-sintetica-123',
                   {'model':'deepseek-flash','max_tokens':coach.MAX_OUTPUT,
                    'messages':[{'role':'system','content':coach.SYSTEM},{'role':'user','content':snapshot['text']}]})]
    assert answer=='Practica respuestas breves.'
    assert rec.file(row,session,'coaching.md').read_text()=='# Coaching con DeepSeek\n\nPractica respuestas breves.\n'
    assert rec.feedback(row,session)['coaching']=='Practica respuestas breves.'
    entry=list(sr._usage_entries())[-1]
    assert (entry['via'],entry['provider'],entry['model'],entry['ok'],entry['input_tokens'])==('coaching','deepseek','deepseek-flash',True,640)


def test_privacy_fails_closed_if_local_name_detection_missing(prepared,monkeypatch):
    row,session=ready(prepared)
    detector=coach.local_names
    monkeypatch.setattr(coach,'local_names',lambda _: (_ for _ in ()).throw(ValueError('local detector absent')))
    with pytest.raises(ValueError,match='detector absent'):
        coach.preview(row,session,[])
    calls=[]
    result=detector('Synthetic words',runner=lambda *a,**kw: (calls.append((a,kw)) or SimpleNamespace(returncode=0,stdout='["Mira Vale"]')))
    assert result==['Mira Vale'] and calls[0][1]['input']=='Synthetic words'


def test_anthropic_transport_is_text_only_pinned_and_does_not_follow_redirects():
    calls=[]
    def opener(request,**kw):
        calls.append(request)
        return io.BytesIO(json.dumps({'content':[{'type':'text','text':'Synthetic feedback'}]}).encode())
    assert coach.call_api('Sanitized example','synthetic-test-credential',opener)=='Synthetic feedback'
    request=calls[0]
    assert request.full_url=='https://api.anthropic.com/v1/messages'
    payload=json.loads(request.data)
    assert payload['messages']==[{'role':'user','content':'Sanitized example'}]
    assert 'audio' not in json.dumps(payload)
    assert coach.NoRedirect().redirect_request(None,None,307,'',{},'https://elsewhere.invalid') is None
    def bad(*args,**kwargs): raise urllib.error.HTTPError('https://api.anthropic.com',401,'secret server error',{},io.BytesIO(b'private'))
    with pytest.raises(ValueError,match='No pude consultar Claude') as exc:
        coach.call_api('private transcript','synthetic-test-credential',bad)
    assert 'private' not in str(exc.value) and 'credential' not in str(exc.value)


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


def test_recording_http_auth_csrf_intake_review_and_local_evaluation(running,monkeypatch):
    b=running.browser
    key=_key(running,'Senior Program Manager, Operations')
    url='/grabaciones?'+urllib.parse.urlencode({'k':key})
    assert b.get(url,cookie=False)[0]==403
    assert b.post('/grabaciones/evaluar',{'k':key})[0]==403
    page=b.get(url)[2]
    assert 'Arrastra aquí' in page and '¿Les importa si grabo' in page
    csrf=b.csrf()
    path='/grabaciones/subir?'+urllib.parse.urlencode(dict(k=key,fecha=TODAY,ronda='screen',extension='.m4a'))
    assert raw_upload(b,path,b'synthetic')[0]==403
    assert raw_upload(b,path,b'synthetic',csrf,Origin='https://untrusted.invalid')[0]==403
    status,body=raw_upload(b,path,b'synthetic',csrf)
    assert status==200
    detail=json.loads(body)['url']
    session=urllib.parse.parse_qs(urllib.parse.urlsplit(detail).query)['sesion'][0]
    assert 'Transcripción local pendiente' in b.get(detail)[2]
    row=__import__('tooling.app_core',fromlist=['find_row']).find_row(key,running.targets)
    rec.save_segments(row,session,segments())
    form=dict(csrf=csrf,k=key,sesion=session)
    b.post('/grabaciones/evaluar',form)
    page=b.get(detail)[2]
    assert 'Para la próxima' in page and 'Revisar con Claude' in page and 'Nueva · añadida' in page
    assert 'resultado explícito' in page.lower()
    audio='/grabaciones/audio?'+urllib.parse.urlencode(dict(k=key,sesion=session))
    assert b.get(audio,cookie=False)[0]==403
    assert b.get(audio,headers={'Range':'bytes=0-3'})[0]==206
    assert b.get(audio,headers={'Range':'bytes=999-'})[0]==416
    assert b.get(audio.replace(session,'../../outside'))[0]==404
    monkeypatch.setattr(coach,'local_names',lambda _:['Mira Vale','Sol Reed','Northstar Labs'])
    before=rec.file(row,session,'coaching.md').exists()
    privacy=b.post('/grabaciones/privacidad',{**form,'nombres':'Mira\nSol'})
    assert privacy[0]==200 and 'Revisar antes de enviar' in privacy[2]
    assert 'Northstar' not in privacy[2] and not before
    assert b.post('/grabaciones/coaching',form)[0]==303
    assert not rec.file(row,session,'coaching.md').exists()


def test_debrief_requires_exact_selection_when_two_rounds_share_a_day(prepared,monkeypatch):
    _,row,_=prepared
    session=intake(row)
    rec.save_segments(row,session,segments())
    notes=[dict(id=1,stage='Phone Screen',saved_on=TODAY,mood='Bien',question='Trayectoria',weakness='SQL en vivo',next_step='next'),
           dict(id=2,stage='Technical',saved_on=TODAY,mood='Bien',question='Datos y planeación',weakness='Me faltaron cifras',next_step='next')]
    monkeypatch.setattr(rec.interviews,'records',lambda _:notes)
    assert rec.evaluate(row,session)['debrief'] is None
    assert rec.evaluate(row,session,'2')['debrief']==notes[1]
    with pytest.raises(ValueError,match='no corresponde'):
        rec.evaluate(row,session,'missing')


def test_missing_key_and_tampered_preview_never_call_api(prepared):
    row,session=ready(prepared)
    snapshot=coach.preview(row,session,[],detector=lambda _:['Mira Vale','Sol Reed','Northstar Labs'])
    calls=[]
    store=SimpleNamespace(get=lambda account:(calls.append(account) or None))
    with pytest.raises(ValueError,match='Falta tu clave'):
        coach.coach(row,session,snapshot,True,keychain=store,api=lambda *_:pytest.fail('no API without key'))
    assert calls==[rec.KEYCHAIN_ACCOUNT]
    changed={**snapshot,'text':'Unreviewed text'}
    with pytest.raises(ValueError,match='Revisa de nuevo'):
        coach.coach(row,session,changed,True,keychain=store,api=lambda *_:pytest.fail('no unreviewed request'))
    assert calls==[rec.KEYCHAIN_ACCOUNT]


def fake_exe(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text('#!/bin/sh\nexit 0\n')
    path.chmod(0o755)
    return path


def test_package_path_finds_homebrew_ffmpeg_and_hands_it_to_the_transcriber(prepared,tmp_path,monkeypatch):
    # The package exports PATH=/usr/bin:/bin:/usr/sbin:/sbin, which has no Homebrew.
    _,row,_=prepared
    session=intake(row)
    monkeypatch.setenv('PATH','/usr/bin:/bin:/usr/sbin:/sbin')
    brew=tmp_path/'homebrew'/'bin'
    fake_exe(brew/'ffmpeg')
    python=fake_exe(tmp_path/'env'/'bin'/'python')
    model=model_folder(tmp_path)
    monkeypatch.setenv('INTERVIEW_TRANSCRIBE_PYTHON',str(python))
    monkeypatch.setenv('INTERVIEW_TRANSCRIBE_MODEL',str(model))
    monkeypatch.setattr(rec,'BREW_DIRS',('/nonexistent-dir',))
    assert rec.find_ffmpeg() is None and [n for n,_ in rec.missing()]==['ffmpeg']
    monkeypatch.setattr(rec,'BREW_DIRS',('/nonexistent-dir',str(brew)))
    assert rec.find_ffmpeg()==str(brew/'ffmpeg') and rec.missing()==[]
    seen=[]
    def runner(args,**kwargs):
        seen.append(kwargs['env'])
        Path(args[args.index('--output-path')+1]+'.json').write_text(COHERE_JSON.read_text(encoding='utf-8'),encoding='utf-8')
        return SimpleNamespace(returncode=0)
    rec.local_transcribe(rec.audio_path(rec.load(row,session)),runner)
    assert seen[0]['PATH'].split(':')[0]==str(brew) and seen[0]['HF_HUB_OFFLINE']=='1'


def test_missing_pieces_each_come_with_their_exact_step(tmp_path,monkeypatch):
    monkeypatch.setenv('INTERVIEW_DATA_DIR',str(tmp_path/'data'))
    monkeypatch.delenv('INTERVIEW_TRANSCRIBE_PYTHON',raising=False)
    monkeypatch.delenv('INTERVIEW_TRANSCRIBE_MODEL',raising=False)
    monkeypatch.setattr(rec.shutil,'which',lambda *_,**__:None)
    steps=dict(rec.missing())
    assert list(steps)==['ffmpeg','el entorno mlx-audio (con Python 3.11 o más)','el modelo Cohere (unos 2,6 GB)']
    assert steps['ffmpeg']=='brew install ffmpeg'
    assert f'{tmp_path}/data/transcription-env' in steps['el entorno mlx-audio (con Python 3.11 o más)'] and str(rec.REQUIREMENTS_ENV) in steps['el entorno mlx-audio (con Python 3.11 o más)']
    assert f"local_dir='{tmp_path}/data/models/cohere-transcribe-2.0-8bit'" in steps['el modelo Cohere (unos 2,6 GB)']


def two_voices():
    return [dict(start=0,end=4,speaker='?',text='Cuéntame de tu experiencia.'),
            dict(start=4.5,end=20,speaker='?',text='Trabajé en planeación y reduje retrasos 12%.'),
            dict(start=20.5,end=24,speaker='?',text='¿Y un conflicto con tu equipo?')]


TURNS=[{'start':0,'end':4.2,'voice':'A'},{'start':4.2,'end':20.2,'voice':'B'},{'start':20.2,'end':25,'voice':'A'}]


def test_voices_are_proposed_by_overlap_and_only_the_person_confirms(prepared):
    _,row,_=prepared
    session=intake(row)
    proposed=rec.propose_voices(two_voices(),TURNS)
    assert [s['voice'] for s in proposed]==['A','B','A']
    rec.save_segments(row,session,proposed)
    data=rec.transcript(row,session)
    assert rec.voices(data)==['A','B']
    with pytest.raises(ValueError,match='Elige una de las voces'):
        rec.propose_self(row,session,'C',rec.revision(row,session))
    rec.propose_self(row,session,'B',rec.revision(row,session))
    data=rec.transcript(row,session)
    assert [(s['speaker'],s['proposal']) for s in data['segments']]==[('?','otra'),('?','yo'),('?','otra')]
    with pytest.raises(ValueError,match='Confirma tu voz'):
        rec.evaluate(row,session)  # a proposal is not a confirmation
    confirmed=[{**{k:v for k,v in s.items() if k!='proposal'},'speaker':s['proposal']} for s in data['segments']]
    confirmed[2]['speaker']='yo'  # the person corrects one tramo
    rec.save_segments(row,session,confirmed,expected=rec.revision(row,session))
    final=rec.transcript(row,session)
    assert [s['speaker'] for s in final['segments']]==['otra','yo','yo'] and not any('proposal' in s for s in final['segments'])
    assert rec.evaluate(row,session)['answers']>=1


def test_voice_screen_asks_which_voice_is_yours_and_lists_missing_pieces(running,monkeypatch):
    b=running.browser
    key=_key(running,'Senior Program Manager, Operations')
    monkeypatch.setattr(rec.shutil,'which',lambda *_,**__:None)
    monkeypatch.setenv('INTERVIEW_DATA_DIR',str(Path(retro_watch.REC).parent/'nodata'))
    monkeypatch.delenv('INTERVIEW_TRANSCRIBE_PYTHON',raising=False)
    monkeypatch.delenv('INTERVIEW_TRANSCRIBE_MODEL',raising=False)
    csrf=b.csrf()
    path='/grabaciones/subir?'+urllib.parse.urlencode(dict(k=key,fecha=TODAY,ronda='screen',extension='.m4a'))
    status,body=raw_upload(b,path,b'synthetic',csrf)
    assert status==200
    url=json.loads(body)['url']
    page=b.get(url)[2]
    assert 'Falta ffmpeg: <code>brew install ffmpeg</code>' in page and 'no instala ni descarga nada' in page
    assert 'Transcribir en este Mac' not in page
    from tooling import app_core
    row=app_core.find_row(key,running.targets)
    session=urllib.parse.parse_qs(urllib.parse.urlparse(url).query)['sesion'][0]
    rec.save_segments(row,session,rec.propose_voices(two_voices(),TURNS))
    page=b.get(url)[2]
    assert '¿Cuál voz eres tú?' in page and 'marca cada tramo' not in page.lower() and 'Voz B:' in page
    chosen=b.post('/grabaciones/voz',{'k':key,'sesion':session,'voz':'B','revision':rec.revision(row,session),'csrf':csrf})
    assert chosen[0]==303
    page=b.get(url)[2]
    assert '¿Cuál voz eres tú?' not in page and 'value="yo" selected' in page
    assert 'Tramo 2 · 0.1 min · propuesta: guarda para confirmar' in page


def test_voice_model_step_is_optional_and_the_doc_repeats_the_exact_commands(tmp_path,monkeypatch):
    monkeypatch.setenv('INTERVIEW_DATA_DIR',str(tmp_path/'data'))
    name,step=rec.diar_missing()
    assert 'sherpa-onnx' in name and f'cd "{tmp_path}/data/models/diarization"' in step and str(rec.REQUIREMENTS_DIAR) in step
    # A failed or cut download must not leave a file diar_missing() accepts as installed.
    assert step.count('curl -fL')==2 and 'curl -L' not in step
    assert 'curl -fL -o embedding.onnx.part' in step and step.endswith('mv embedding.onnx.part embedding.onnx')
    fake_exe(tmp_path/'data'/'transcription-env'/'bin'/'python')
    folder=tmp_path/'data'/'models'/rec.DIAR_DIR
    folder.mkdir(parents=True)
    (folder/'segmentation.onnx').write_text('x')
    assert rec.diar_missing() is not None  # both model files are needed
    (folder/'embedding.onnx').write_text('x')
    assert rec.diar_missing() is not None  # models without the package would fail every run
    (tmp_path/'data'/'transcription-env'/'lib'/'python3.12'/'site-packages'/'sherpa_onnx').mkdir(parents=True)
    assert rec.diar_missing() is None
    doc=(Path(__file__).parent.parent/'docs'/'interview-recordings.md').read_text(encoding='utf-8')
    import re
    pin=re.search(r'mlx-audio==[\d.]+',rec.REQUIREMENTS_ENV.read_text()).group(0)
    assert rec.SHERPA_PIN in rec.REQUIREMENTS_DIAR.read_text()
    cohere=re.search(r"mlx-community/[\w.-]+",rec.MODEL_STEPS).group(0)
    assert rec.REQUIREMENTS_ENV.name in doc and rec.REQUIREMENTS_DIAR.name in doc
    assert cohere in doc and rec.SEGMENTATION_URL in doc and rec.EMBEDDING_URL in doc


def test_transcriber_and_diarizer_do_not_inherit_the_package_pythonpath(prepared,tmp_path,monkeypatch):
    _,row,_=prepared
    session=intake(row)
    python=fake_exe(tmp_path/'env'/'bin'/'python')
    fake_exe(tmp_path/'brew'/'ffmpeg')
    model=model_folder(tmp_path)
    monkeypatch.setenv('INTERVIEW_TRANSCRIBE_PYTHON',str(python))
    monkeypatch.setenv('INTERVIEW_TRANSCRIBE_MODEL',str(model))
    monkeypatch.setenv('PYTHONPATH','/Applications/Hunter.app/Contents/Resources/pkgs')
    monkeypatch.setattr(rec,'BREW_DIRS',(str(tmp_path/'brew'),))
    seen=[]
    def runner(args,**kwargs):
        seen.append((args,kwargs['env']))
        return SimpleNamespace(returncode=0,stdout=b'[{"start":0,"end":4,"voice":"0"}]')
    turns=rec.local_diarize(rec.audio_path(rec.load(row,session)),runner)
    assert turns==[{'start':0,'end':4,'voice':'0'}]
    def transcriber(args,**kwargs):
        seen.append((args,kwargs['env']))
        Path(args[args.index('--output-path')+1]+'.json').write_text(COHERE_JSON.read_text(encoding='utf-8'),encoding='utf-8')
        return SimpleNamespace(returncode=0)
    rec.local_transcribe(rec.audio_path(rec.load(row,session)),transcriber)
    assert len(seen)==2
    for args,call_env in seen:
        assert 'PYTHONPATH' not in call_env and call_env['HF_HUB_OFFLINE']=='1' and args[0]==str(python)


def test_voice_ids_from_zero_survive_and_match_the_form_value(prepared):
    _,row,_=prepared
    session=intake(row)
    turns=[{'start':0,'end':4.2,'voice':0},{'start':4.2,'end':25,'voice':1}]
    rec.save_segments(row,session,rec.propose_voices(two_voices(),turns))
    data=rec.transcript(row,session)
    assert rec.voices(data)==['0','1'] and [s['voice'] for s in data['segments']]==['0','1','1']
    rec.propose_self(row,session,'0',rec.revision(row,session))
    assert [s['proposal'] for s in rec.transcript(row,session)['segments']]==['yo','otra','otra']


def worker_setup(prepared,tmp_path,monkeypatch,diarizer):
    from tooling import recordings_ui
    _,row,_=prepared
    session=intake(row)
    monkeypatch.setenv('INTERVIEW_DATA_DIR',str(tmp_path/'data'))
    folder=tmp_path/'data'/'models'/rec.DIAR_DIR
    folder.mkdir(parents=True)
    (folder/'segmentation.onnx').write_text('x')
    (folder/'embedding.onnx').write_text('x')
    fake_exe(tmp_path/'data'/'transcription-env'/'bin'/'python')
    (tmp_path/'data'/'transcription-env'/'lib'/'python3.12'/'site-packages'/'sherpa_onnx').mkdir(parents=True)
    monkeypatch.setattr(rec,'local_transcribe',lambda audio:two_voices())
    monkeypatch.setattr(rec,'local_diarize',diarizer)
    monkeypatch.setattr(rec,'dependencies',lambda:('/fake/python',tmp_path))
    app=SimpleNamespace(lock=__import__('threading').RLock())
    views=recordings_ui.Views(app,lambda key:row,lambda:TODAY,None)
    views.start_transcription(row,session)
    import time
    for _ in range(100):
        if rec.transcript(row,session): break
        time.sleep(0.05)
    return row,session,views


def test_worker_saves_proposed_voices_from_the_diarizer(prepared,tmp_path,monkeypatch):
    row,session,views=worker_setup(prepared,tmp_path,monkeypatch,lambda audio:TURNS)
    assert [s['voice'] for s in rec.transcript(row,session)['segments']]==['A','B','A']


def test_worker_keeps_the_transcript_when_the_diarizer_fails(prepared,tmp_path,monkeypatch):
    def broken(audio): raise ValueError('boom')
    row,session,views=worker_setup(prepared,tmp_path,monkeypatch,broken)
    data=rec.transcript(row,session)
    assert len(data['segments'])==3 and not rec.voices(data)
    import time
    for _ in range(100):
        if 'Transcripción lista' in views.jobs[(row['key'],session)]: break
        time.sleep(0.05)
    assert 'No pude proponer quién habla; confirma cada tramo a mano.' in views.jobs[(row['key'],session)]


def test_review_save_confirms_only_what_the_person_chose(prepared):
    from tooling import recordings_ui
    _,row,_=prepared
    session=intake(row)
    rec.save_segments(row,session,rec.propose_voices(two_voices(),TURNS))
    rec.propose_self(row,session,'B',rec.revision(row,session))
    views=recordings_ui.Views(SimpleNamespace(lock=None),lambda key:row,lambda:TODAY,None)
    flashes=[]
    h=SimpleNamespace(_flash=lambda *a:flashes.append(a),_redirect=lambda *a:None)
    form={'k':row['key'],'sesion':session,'revision':rec.revision(row,session),
          'voz0':'otra','voz1':'?','voz2':'yo','texto0':'a','texto1':'b','texto2':'c'}
    views.action(h,form,'review')
    data=rec.transcript(row,session)
    assert [s['speaker'] for s in data['segments']]==['otra','?','yo']
    assert not any('proposal' in s for s in data['segments'])  # the person's «Por confirmar» stays unconfirmed


def test_screen_offers_transcription_when_every_piece_is_present(running,tmp_path,monkeypatch):
    b=running.browser
    key=_key(running,'Senior Program Manager, Operations')
    python=fake_exe(tmp_path/'env'/'bin'/'python')
    fake_exe(tmp_path/'brew'/'ffmpeg')
    monkeypatch.setattr(rec,'BREW_DIRS',(str(tmp_path/'brew'),))
    monkeypatch.setenv('INTERVIEW_TRANSCRIBE_PYTHON',str(python))
    monkeypatch.setenv('INTERVIEW_TRANSCRIBE_MODEL',str(model_folder(tmp_path)))
    monkeypatch.setenv('INTERVIEW_DATA_DIR',str(tmp_path/'nodata'))
    monkeypatch.setattr(rec.shutil,'which',lambda name,path=None:str(python) if name==str(python) else (str(tmp_path/'brew'/'ffmpeg') if path and name=='ffmpeg' else None))
    csrf=b.csrf()
    path='/grabaciones/subir?'+urllib.parse.urlencode(dict(k=key,fecha=TODAY,ronda='screen',extension='.m4a'))
    url=json.loads(raw_upload(b,path,b'synthetic',csrf)[1])['url']
    page=b.get(url)[2]
    assert 'Transcribir en este Mac' in page and 'Falta ffmpeg' not in page
    assert 'falta sherpa-onnx y los modelos de voces' in page
