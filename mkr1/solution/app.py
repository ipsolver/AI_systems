"""StudyForge AI: local lecture-to-study-material web app."""
import hashlib
import json
import random
import time
from pathlib import Path
import streamlit as st
from document_reader import read_document, prepare_pages
from generator import MODELS, available_models, generate, GenerationError
from storage import new_run, save, history, compare, export_run, update_report, now

st.set_page_config(page_title='StudyForge AI', page_icon='📚', layout='wide')
S=st.session_state
st.title('StudyForge AI')
st.caption('Перетвори лекцію на матеріал для самоперевірки · локальна Qwen3 · без хмарного API')

with st.sidebar:
    st.header('Налаштування')
    model=st.selectbox('Модель Ollama', MODELS, help='Q4 — менше пам’яті; Q8 — альтернативна квантизація.')
    if st.button('Перевірити Ollama'):
        try:
            models=available_models()
            if model in models: st.success('Ollama працює, модель доступна.')
            else: st.error('Обраної моделі немає в ollama list.')
            st.caption(', '.join(models))
        except GenerationError as e: st.error(str(e))
    st.divider()
    st.caption('Документи надсилаються лише локальній Ollama на 127.0.0.1:11434. Експорт доказів — окрема дія.')
    st.caption('Рівень 2: AI + Tools. Джерело кожного завдання — фрагмент лекції.')


def activate(run):
    S['run']=run
    S['study_epoch']=S.get('study_epoch',0)+1
    S['card_index']=0; S['revealed']=False; S['flash_marks']={}
    S['quiz_answers']={}; S['quiz_done']=False
    S.pop('review_start',None)


def source(card):
    p=card['source_page']
    with st.expander(f'Джерело: сторінка {p}' if p else f"Джерело: {card['source_chunk']}"):
        st.text(card['quote'])


def json_text(obj):
    return json.dumps(obj,ensure_ascii=False,indent=2)

page=st.radio('Розділ', ['Створення','Картки','Тест','Оцінювання МКР','Історія'],horizontal=True,label_visibility='collapsed')

if page=='Створення':
    st.subheader('1 · Додай лекцію')
    method=st.radio('Джерело',['Файл PDF / TXT','Вставити текст'],horizontal=True)
    if method=='Файл PDF / TXT':
        uploaded=st.file_uploader('Вибери документ',type=['pdf','txt'])
        raw=uploaded.getvalue() if uploaded else b''
        name=Path(uploaded.name).name if uploaded else ''
    else:
        name=st.text_input('Назва лекції','Моя лекція')
        text=st.text_area('Текст лекції',height=220)
        raw=text.encode('utf-8')
    st.subheader('2 · Вибери формат')
    c1,c2,c3,c4=st.columns(4)
    count=c1.selectbox('Кількість завдань',[5,10,15],index=1)
    mode=c2.selectbox('Режим',['mixed','flashcard','quiz'],format_func=lambda x:{'mixed':'Змішаний','flashcard':'Flashcards','quiz':'Тест'}[x])
    difficulty=c3.selectbox('Складність',['easy','medium','hard'],index=1,format_func=lambda x:{'easy':'Легка','medium':'Середня','hard':'Вища'}[x])
    language=c4.selectbox('Мова',['Ukrainian','English'],format_func=lambda x:'Українська' if x=='Ukrainian' else 'Англійська')
    st.subheader('3 · Вимірювання до AI (для МКР)')
    st.caption('До запуску AI вручну створи таку саму кількість завдань того самого типу з цієї лекції, перевір їх за текстом і заміряй загальний час. Можна пропустити для звичайного навчання.')
    measure=st.checkbox('Записати ручний baseline')
    baseline=None
    if measure:
        b1,b2=st.columns(2)
        seconds=b1.number_input('Час вручну, секунд',min_value=1.0,value=None,step=1.0,placeholder='Введи реальний замір')
        correct=b2.number_input('Правильні та придатні завдання вручну',min_value=0,max_value=count,value=None,placeholder='Реальна кількість')
        baseline={'seconds':seconds,'correct':correct,'count':count}
        baseline_note=st.text_area('Ручні завдання / нотатки (необов’язково; будуть у доказах при експорті)')
        baseline['notes']=baseline_note
    if st.button('Згенерувати матеріали',type='primary',disabled=not bool(raw)):
        try:
            if measure and (baseline['seconds'] is None or baseline['correct'] is None):
                raise ValueError('Заповни обидва поля ручного baseline або вимкни його.')
            if model not in available_models():
                raise GenerationError('Модель відсутня. Перевір ollama list.')
            started=time.perf_counter()
            if method=='Файл PDF / TXT': chunks,info=read_document(name,raw)
            else: chunks,info=prepare_pages([(None,raw.decode('utf-8'))])
            extraction_s=time.perf_counter()-started
            st.info(f"Текст: {info['chars']} символів · фрагментів: {info['chunks']}")
            if info['skipped_pages']: st.warning('Пропущені короткі/нетекстові сторінки: '+', '.join(map(str,info['skipped_pages'])))
            bar=st.progress(0,text='Підготовка до генерації')
            def progress(done,total,label): bar.progress(min(done/total,1.0),text=f'{label} · {done}/{total}')
            cards,stats=generate(chunks,model,count,mode,difficulty,language,progress)
            stats['llm_seconds']=stats['seconds']; stats['extraction_seconds']=round(extraction_s,3)
            stats['seconds']=round(stats['seconds']+extraction_s,3)
            run=new_run(name,model,{'count':count,'mode':mode,'difficulty':difficulty,'language':language},info,cards,stats,baseline,hashlib.sha256(raw).hexdigest())
            activate(run)
            if stats['complete']: st.success(f'Створено {len(cards)} завдань.')
            else: st.warning(f'Отримано лише {len(cards)}/{count}. Решта не пройшла перевірку або виникла помилка. Вигаданих замін немає.')
            st.caption('Перейди в «Картки», «Тест» або «Оцінювання МКР» у верхньому меню.')
        except Exception as e:
            st.error(f'Не вдалося обробити лекцію: {e}')
    if S.get('run'):
        r=S['run']; g=r['generation']
        st.divider(); st.subheader('Активний набір: '+r['source'])
        c1,c2,c3=st.columns(3)
        c1.metric('Прийнято',f"{g['accepted']}/{g['requested']}")
        c2.metric('Час, с',f"{g['seconds']:.1f}")
        c3.metric('Відхилено записів / відповідей',g['rejected'])
        st.caption(f"Модель: {r['model']} · Запитів: {g['requests']} · Вхідних/вихідних токенів успішних JSON-відповідей: {g['prompt_tokens']}/{g['output_tokens']}")
        if g['errors']:
            with st.expander('Попередження генератора'): st.write(g['errors'])
        st.download_button('Завантажити картки JSON',json_text(r['cards']),file_name='study_cards.json',mime='application/json')

elif page=='Історія':
    st.subheader('Збережені локальні запуски')
    records=history()
    if not records: st.info('Ще немає збережених запусків.')
    else:
        for r in records:
            with st.container(border=True):
                st.write(f"{r['source']} · {r['created_at']} · {r['model']}")
                st.caption(f"{r['generation']['accepted']}/{r['generation']['requested']} завдань · {r['generation']['seconds']:.1f} с · {r['id']}")
                if st.button('Відкрити набір',key='open_'+r['id']): activate(r); st.success('Набір активовано. Обери режим навчання.')
                st.download_button('JSON запуску',json_text(r),file_name=f"{r['id']}.json",key='download_'+r['id'],mime='application/json')

else:
    if not S.get('run'):
        st.info('Спочатку створи матеріали або відкрий збережений набір в «Історії».')
        st.stop()
    run=S['run']; cards=run['cards']; epoch=S['study_epoch']
    st.caption(f"Активна лекція: {run['source']} · {run['model']} · {run['id']}")
    if page=='Картки':
        # Quiz items also have a question and an answer, but only flashcard items are in this mode.
        flash=[c for c in cards if c['type']=='flashcard']
        if not flash: st.info('У цьому наборі немає Flashcards. Створи змішаний режим або картки.'); st.stop()
        i=S['card_index']; c=flash[i]
        st.progress((i+1)/len(flash),text=f'Картка {i+1} із {len(flash)}')
        with st.container(border=True):
            st.subheader(c['question'])
            if st.button('Показати / приховати відповідь',type='primary'): S['revealed']=not S['revealed']
            if S['revealed']:
                st.success(c['answer']); source(c)
                a,b=st.columns(2)
                if a.button('Знаю'): S['flash_marks'][i]=True
                if b.button('Повторити'): S['flash_marks'][i]=False
        a,b=st.columns(2)
        if a.button('← Попередня',disabled=i==0): S['card_index']-=1; S['revealed']=False; st.rerun()
        if b.button('Наступна →',disabled=i==len(flash)-1): S['card_index']+=1; S['revealed']=False; st.rerun()
        st.caption(f"Самооцінка: знаю {sum(S['flash_marks'].values())}, перевірено {len(S['flash_marks'])}/{len(flash)}")
        if st.button('Зберегти самооцінку',disabled=not S['flash_marks']):
            run['flashcard_attempts'].append({'at':now(),'marked':len(S['flash_marks']),'known':sum(S['flash_marks'].values()),'marks':S['flash_marks'].copy()}); save(run); st.success('Збережено.')
    elif page=='Тест':
        quiz=[c for c in cards if c['type']=='quiz']
        if not quiz: st.info('У цьому наборі немає тестів. Створи змішаний режим або тест.'); st.stop()
        st.subheader('Тест із чотирма варіантами')
        if not S['quiz_done']:
            with st.form('quiz_'+str(epoch)):
                choices=[]
                for i,c in enumerate(quiz):
                    st.markdown(f"**{i+1}. {c['question']}**")
                    choices.append(st.radio('Відповідь',range(4),index=None,format_func=lambda j,c=c:c['options'][j],key=f'q_{epoch}_{i}',label_visibility='collapsed'))
                if st.form_submit_button('Завершити тест',type='primary'):
                    if any(v is None for v in choices): st.warning('Дай відповідь на кожне запитання.')
                    else:
                        S['quiz_answers']=dict(enumerate(choices)); S['quiz_done']=True
                        score=sum(x==c['correct_index'] for x,c in zip(choices,quiz))
                        run['quiz_attempts'].append({'at':now(),'score':score,'total':len(quiz),'answers':choices}); save(run); st.rerun()
        else:
            score=sum(S['quiz_answers'][i]==c['correct_index'] for i,c in enumerate(quiz))
            st.metric('Результат тесту',f'{score}/{len(quiz)}',f'{score/len(quiz):.0%}')
            for i,c in enumerate(quiz):
                st.markdown(f"**{i+1}. {c['question']}**")
                chosen=S['quiz_answers'][i]
                if chosen==c['correct_index']: st.success('Правильно: '+c['answer'])
                else: st.error('Твоя відповідь: '+c['options'][chosen]); st.info('Правильна відповідь: '+c['answer'])
                source(c)
            st.caption('Оцінка за ключем, згенерованим AI. Перевір правильність ключа за джерелом.')
            if st.button('Пройти тест ще раз'):
                S['quiz_done']=False; S['quiz_answers']={}; S['study_epoch']+=1; st.rerun()
    elif page=='Оцінювання МКР':
        st.subheader('Ручна перевірка якості та докази')
        st.write('Перевір кожне запитання за цитатою і за самою лекцією: чи воно змістовне, чи правильна відповідь, чи немає іншого правильного варіанта. Не позначай як придатне, якщо є помилка.')
        if not cards: st.warning('Немає завдань для перевірки.')
        elif run['review'] is None and 'review_start' not in S:
            if st.button('Почати вимірювання перевірки'): S['review_start']=time.perf_counter(); st.rerun()
        else:
            old=run['review']
            with st.form('review_'+str(epoch)):
                approved=[]
                for i,c in enumerate(cards):
                    st.markdown(f"**{i+1}. {c['question']}**")
                    st.write('Відповідь: '+c['answer'])
                    if c['type']=='quiz': st.write('Варіанти: '+ ' | '.join(c['options']))
                    source(c)
                    if st.checkbox('Коректне та придатне',value=bool(old and i in old['approved_indices']),key=f'review_{epoch}_{i}'): approved.append(i)
                notes=st.text_area('Помилки / обмеження / спостереження',value=old['notes'] if old else '')
                if old:
                    elapsed=st.number_input('Повний час перевірки, секунд',min_value=0.1,value=max(0.1,float(old['seconds'])))
                else: elapsed=None
                if st.form_submit_button('Зберегти оцінювання'):
                    seconds=elapsed if elapsed is not None else time.perf_counter()-S['review_start']
                    run['review']={'at':now(),'seconds':round(seconds,3),'approved_indices':approved,'notes':notes}; save(run); S.pop('review_start',None); st.rerun()
        if run['review']:
            st.metric('Придатні за ручною перевіркою',f"{len(run['review']['approved_indices'])}/{len(cards)}")
        result=compare(run)
        if result:
            c1,c2,c3=st.columns(3)
            c1.metric('До AI, с',f"{result['before_s']:.1f}")
            c2.metric('Після AI, с',f"{result['after_s']:.1f}")
            c3.metric('Економія часу',f"{result['saving_pct']:.1f}%")
            st.caption('Після = витягування тексту + генерація + ручна перевірка. Негативна економія означає, що AI повільніший.')
        else: st.info('Для парного вимірювання потрібні baseline, повний набір та завершена ручна перевірка.')
        st.divider(); st.write('Експорт для викладача')
        consent=st.checkbox('Я перевірив, що в цьому запуску немає приватних даних і я можу поширювати цитати/матеріали.')
        if st.button('Експортувати запуск у evidence/ та оновити таблицю report.md',disabled=not consent):
            try:
                path=export_run(run); report=update_report()
                st.success(f'Збережено {path.name}; таблицю report.md оновлено.')
            except (OSError,ValueError) as e: st.error(str(e))
        st.download_button('Завантажити повний JSON запуску (локальна копія)',json_text(run),file_name=run['id']+'.json',mime='application/json')
