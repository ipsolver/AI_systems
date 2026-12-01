"""Local records, evidence export and measured comparison."""
from pathlib import Path
from datetime import datetime, timezone
import json
import uuid
import shutil

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
DATA=HERE/'.studyforge'
EVIDENCE=ROOT/'evidence'


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def write_json(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    temp.replace(path)


def new_run(name, model, settings, document_info, cards, stats, baseline, sha256):
    run={'id':uuid.uuid4().hex[:12],'created_at':now(),'source':name,'source_sha256':sha256,
         'model':model,'settings':settings,'document':document_info,'cards':cards,'generation':stats,
         'baseline':baseline,'review':None,'quiz_attempts':[],'flashcard_attempts':[]}
    save(run)
    return run


def save(run):
    write_json(DATA/(run['id']+'.json'),run)


def history():
    records=[]
    for p in DATA.glob('*.json'):
        try:
            records.append(json.loads(p.read_text(encoding='utf-8')))
        except (ValueError,OSError):
            pass
    return sorted(records,key=lambda r:r['created_at'],reverse=True)


def compare(run):
    b,r=run['baseline'],run['review']
    # Only paired, fully reviewed runs with equal requested counts are comparable.
    if not b or not r or not run['generation']['complete'] or b['count']!=run['generation']['requested']:
        return None
    before=b['seconds']; after=run['generation']['seconds']+r['seconds']
    return {'id':run['id'],'source':run['source'],'count':b['count'],'before_s':before,
            'after_s':round(after,3),'before_ok':b['correct'],'after_ok':len(r['approved_indices']),
            'saving_pct':round((1-after/before)*100,2),
            'review_s':r['seconds'],'generation_s':run['generation']['seconds']}


def export_run(run):
    """Explicit export after user confirms lecture excerpts can be shared."""
    path=EVIDENCE/'runs'/(run['id']+'.json')
    write_json(path,run)
    return path


def exported():
    return [json.loads(p.read_text(encoding='utf-8')) for p in sorted((EVIDENCE/'runs').glob('*.json'))]


def metric_markdown(records):
    rows=[v for run in records if (v:=compare(run)) is not None]
    overview = f'Експортовано запусків: {len(records)}; повних наборів: {sum(r["generation"]["complete"] for r in records)}; неповних: {sum(not r["generation"]["complete"] for r in records)}. Неповні й непарні запуски не включені до порівняння часу.'
    if not rows:
        return overview + '\n\n' + 'Поки немає експортованих парних вимірювань. Заповніть baseline та ручну перевірку після AI.'
    before=sum(x['before_s'] for x in rows); after=sum(x['after_s'] for x in rows)
    count=sum(x['count'] for x in rows); b_ok=sum(x['before_ok'] for x in rows); a_ok=sum(x['after_ok'] for x in rows)
    lines=[overview, '', f'Парних запусків: {len(rows)}. Запланованих і отриманих завдань: {count}.', '',
           '| Показник | До AI | Після AI |','|---|---:|---:|',
           f'| Сумарний час підготовки, с | {before:.1f} | {after:.1f} |',
           f'| Коректні за ручною оцінкою | {b_ok}/{count} ({b_ok/count:.1%}) | {a_ok}/{count} ({a_ok/count:.1%}) |',
           f'| Економія часу | — | {(1-after/before):.1%} |',
           '| Плата за API | 0 | 0 (локальна модель; електроенергію не виміряно) |','',
           'Час після AI = витягування тексту + генерація (включно з повторними запитами) + ручна перевірка. '
           'Час проходження тесту не входить до часу підготовки. Вимірювання не доводять поліпшення успішності.', '',
           '| Запуск | Документ | Кількість | До, с | Після, с | Правильні до/після |', '|---|---|---:|---:|---:|---:|']
    for x in rows:
        name=x['source'].replace('|','/').replace('\n',' ')
        lines.append(f"| {x['id']} | {name} | {x['count']} | {x['before_s']:.1f} | {x['after_s']:.1f} | {x['before_ok']}/{x['after_ok']} |")
    return '\n'.join(lines)


def update_report():
    path=ROOT/'report.md'
    text=path.read_text(encoding='utf-8')
    left='<!-- METRICS_START -->'; right='<!-- METRICS_END -->'
    a, sep, rest=text.partition(left)
    _, sep2,b=rest.partition(right)
    if not sep or not sep2:
        raise ValueError('У report.md немає маркерів METRICS_START / METRICS_END')
    path.write_text(a+left+'\n\n'+metric_markdown(exported())+'\n\n'+right+b,encoding='utf-8')
    return path
