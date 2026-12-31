from datetime import datetime,timedelta
from unittest.mock import Mock
import cv2
import numpy as np
import json
from services.visual_parts import inspect_parts,classify
from routes.bookings import IST, future_slot


def test_screening_output_is_constrained(tmp_path,monkeypatch):
    path=str(tmp_path/'test.jpg')
    cv2.imwrite(path,np.zeros((100,150,3),np.uint8))
    monkeypatch.setenv('OPENAI_API_KEY','fixture-only')
    request=Mock()
    monkeypatch.setattr('services.visual_parts.requests.post',request)
    findings=[dict(part='bonnet',damage='crushed'),dict(part='headlight',damage='broken'),
              dict(part='engine',damage='oil leak'),dict(part='bonnet',damage='crushed')]
    request.return_value.json.return_value={'choices':[{'message':{'content':json.dumps({'findings':findings})}}]}
    rows=inspect_parts(path)
    assert [r['part'] for r in rows]==['bonnet','headlight']
    assert classify(rows)=='severe'
    assert classify([{'label':'Door — scratch'}])=='minor'
    assert classify([{'label':'Headlight — broken'}])=='moderate'
    assert classify([])=='Uncertain'


def test_slots_are_future_india_time():
    today=datetime.now(IST).date()
    assert not future_slot(str(today-timedelta(days=1)),'04:00 PM')
    assert future_slot(str(today+timedelta(days=1)),'09:00 AM')
