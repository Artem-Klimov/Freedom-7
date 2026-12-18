"""Сборка отчёта из предоставленного шаблона, исходных CSV и готового расчёта.

Запуск: run_python.cmd report/build_report.py --template <main.docx>
После сборки обновить поля в Word и экспортировать PDF.
Исходный шаблон и NASA PDF не изменяются и не публикуются.
"""
from pathlib import Path
import argparse, csv, json, re, sys, copy, hashlib
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.deps'))
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from docx import Document
from docx.text.paragraph import Paragraph
from docx.shared import Cm, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH as A
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree
import latex2mathml.converter

FOLDER=ROOT/'report'; FIG=FOLDER/'figures'
RESULT=ROOT/'model/results/fixed-validation-20261213-222303'
RUN=ROOT/'runs/validation-20261213-222303-telemetry.csv'
EVENTS=ROOT/'runs/validation-20261213-222303-events.csv'
def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def fmt(value,n=2):return f'{float(value):.{n}f}'.replace('.',',')

def plots():
    FIG.mkdir(exist_ok=True)
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':11,'axes.grid':True,'grid.alpha':.22})
    data=read_csv(RUN); events=read_csv(EVENTS)
    offset=json.loads((RESULT/'summary.json').read_text(encoding='utf-8'))['clock']['offset_s']
    t=np.array([float(r['t_s'])-offset for r in data])
    fig,ax=plt.subplots(3,1,figsize=(10,8),sharex=True)
    for a,col,label,scale in zip(ax,['altitude_m','vertical_speed_m_s','g_force_g'],['Высота ASL, км','Вертикальная скорость, м/с','Перегрузка, g'],[.001,1,1]):
        a.plot(t,[float(r[col])*scale for r in data],color='#125f8c',lw=1.6);a.set_ylabel(label)
        for at in [125.1,315.42,570.94,594.32]:a.axvline(at,color='gray',ls=':',lw=.8)
    ax[-1].set(xlabel='Время от команды запуска, с',xlim=(0,760))
    fig.tight_layout();fig.savefig(FIG/'flight_overview.png',dpi=180);plt.close(fig)
    fig,ax=plt.subplots(2,1,figsize=(10,6.6),sharex=True)
    for a,col,label in zip(ax,['vertical_speed_m_s','g_force_g'],['Вертикальная скорость, м/с','Перегрузка, g']):
        mask=(t>=550)&(t<=760)
        a.plot(t[mask],np.array([float(r[col]) for r in data])[mask],color='#125f8c')
        a.set_ylabel(label)
        for at,label2 in [(570.94,'Стабилизирующий'),(594.32,'Основной'),(604.92,'Амортизатор')]:a.axvline(at,lw=.8,ls='--',label=label2)
    ax[0].legend(fontsize=9);ax[-1].set(xlabel='Время от команды запуска, с',xlim=(550,760))
    fig.tight_layout();fig.savefig(FIG/'descent_detail.png',dpi=180);plt.close(fig)
    for name in ['trajectory.png','errors.png','mass-thrust-load.png']:(FIG/name).write_bytes((RESULT/name).read_bytes())
    exp=[(100.04,41.1997,6555.014,9.383),(105.16,55.8342,6890.496,10.176),(115.12,92.917,7543.115,9.842),(125.10,161.0943,8197.424,10.647),(127.68,189.8893,8366.095,9.762)]
    fig,ax=plt.subplots(3,1,figsize=(10,8),sharex=True)
    for a,j,label in zip(ax,[1,2,3],['Апогей ASL, км','Расход смеси, кг','Максимум за полёт, g']):
        a.bar(range(5),[r[j] for r in exp],color=['#8c9ca8']*3+['#125f8c','#8c9ca8']);a.set_ylabel(label)
    ax[-1].set_xticks(range(5),['100,04','105,16','115,12','125,10','127,68*'])
    ax[-1].set_xlabel('Фактическая отсечка, с (* режим по прогнозу апогея)')
    fig.tight_layout();fig.savefig(FIG/'cutoff_experiments.png',dpi=180);plt.close(fig)

def build(template):
    doc=Document(template); source=list(doc.paragraphs)
    patterns={k:copy.deepcopy(source[i]._p) for k,i in [('body',60),('h1',73),('h2',74),('toc1',25),('toc2',28),('contents',24)]}
    # Keep every cover element, styles, section geometry, logo and page footers.
    start=source[24]._p
    body=doc._element.body
    cutting=False
    for child in list(body):
        if child is start:cutting=True
        if cutting and child.tag!=qn('w:sectPr'):body.remove(child)
    def replace_preserving_runs(p,text):
        nodes=p.xpath('.//w:t')
        if nodes:
            nodes[0].text=text
            for n in nodes[1:]:n.text=''
        else:
            r=OxmlElement('w:r');t=OxmlElement('w:t');t.text=text;r.append(t);p.append(r)
    for i,text in [(12,'Моделирование суборбитального полёта Freedom 7 в среде Kerbal Space Program'),(14,'Группа: М8О-111БВ-26'),(16,'Климов Артём Дмитриевич,'),(17,'Сучков Дмитрий Евгеньевич,')]:replace_preserving_runs(source[i]._p,text)
    third=copy.deepcopy(source[17]._p);replace_preserving_runs(third,'Кутьин Александр Дмитриевич');source[17]._p.addnext(third)
    def new(text='',pattern='body'):
        el=copy.deepcopy(patterns[pattern]);
        for c in list(el):
            if c.tag!=qn('w:pPr'):el.remove(c)
        # Preserve source run properties in addition to the paragraph pattern.
        old=patterns[pattern].find(qn('w:r'));r=OxmlElement('w:r')
        if old is not None and old.find(qn('w:rPr')) is not None:r.append(copy.deepcopy(old.find(qn('w:rPr'))))
        t=OxmlElement('w:t');t.text=text;r.append(t);el.append(r)
        body.insert(len(body)-1,el);return Paragraph(el,doc._body)
    def prose(text):
        p=new(text)
        p.paragraph_format.keep_with_next=False
        # Long identifiers may wrap in a separate run without stretching prose.
        if re.match(r'^\d+\. ',text) and bibliography[0]:
            p.paragraph_format.first_line_indent=Cm(0);p.paragraph_format.space_after=Pt(8)
            for r in p.runs:r.font.size=Pt(12)
        return p
    toc=[];bookmark_count=[0]
    def heading(text,level):
        p=new(text,'h1' if level==1 else 'h2')
        p.paragraph_format.keep_with_next=True
        bookmark_count[0]+=1;n=bookmark_count[0];name=f'FreedomHeading{n}'
        st=OxmlElement('w:bookmarkStart');st.set(qn('w:id'),str(n+100));st.set(qn('w:name'),name)
        en=OxmlElement('w:bookmarkEnd');en.set(qn('w:id'),str(n+100));p._p.insert(1,st);p._p.append(en)
        toc.append((text,level,name));return p
    new('СОДЕРЖАНИЕ','contents')
    toc_anchor=doc.paragraphs[-1]._p
    # Filled after all headings are known.
    transform=etree.XSLT(etree.parse(r'C:\Program Files\Microsoft Office\root\Office16\MML2OMML.XSL'))
    def equation(latex):
        p=new();p.alignment=A.CENTER;p.paragraph_format.first_line_indent=Cm(0)
        p.paragraph_format.line_spacing=1.15;p.paragraph_format.space_before=Pt(6);p.paragraph_format.space_after=Pt(6)
        p._p.append(transform(etree.fromstring(latex2mathml.converter.convert(latex).encode())).getroot())
    def caption(text,table=False):
        p=new(text);p.alignment=A.LEFT if table else A.CENTER
        p.paragraph_format.first_line_indent=Cm(0);p.paragraph_format.line_spacing=1.0
        p.paragraph_format.space_after=Pt(8);p.paragraph_format.keep_with_next=table
        for r in p.runs:r.font.size=Pt(12)
    def table(title,rows,widths):
        caption(title,True)
        tb=doc.add_table(rows=0,cols=len(rows[0]));tb.autofit=False
        tb.style='Table Grid'
        for c,w in zip(tb.columns,widths):c.width=Cm(w)
        for i,row in enumerate(rows):
            rr=tb.add_row();pr=rr._tr.get_or_add_trPr();pr.append(OxmlElement('w:cantSplit'))
            if i==0:pr.append(OxmlElement('w:tblHeader'))
            for cell,text,w in zip(rr.cells,row,widths):
                cell.width=Cm(w);cell.text=str(text)
                for p in cell.paragraphs:
                    p.alignment=A.LEFT;p.paragraph_format.first_line_indent=Cm(0)
                    p.paragraph_format.line_spacing=1.05;p.paragraph_format.space_after=Pt(4);p.paragraph_format.space_before=Pt(4)
                    for r in p.runs:r.font.name='Times New Roman';r.font.size=Pt(12);r.bold=i==0
        new().paragraph_format.space_after=Pt(0)
    def picture(file,title):
        p=new();p.alignment=A.CENTER;p.paragraph_format.first_line_indent=Cm(0)
        p.paragraph_format.keep_with_next=True;p.paragraph_format.line_spacing=1
        p.add_run().add_picture(str(FIG/file),width=Cm(16.0))
        caption(title)
    def special(name):
        if name=='NASA_TIMELINE':
            table('Таблица 1 — Историческая хронология MR-3 [1, с. 8–10]',[
                ['T+, с','Событие','Известный параметр'],['0','Старт 5 мая 1961 г.','09:34 EST'],['84','Максимум скоростного напора','Численное значение здесь не задано'],['142','Отсечка и сброс башни спасения','—'],['152','Отделение капсулы','Через 10 с после отсечки'],['190','Начало ручного управления','Проверки ориентации'],['284','Начало ретропоследовательности','Двигатели ещё не включены'],['311','Апогей','187,49 км ASL'],['314','Первое включение ретророкеты','Ещё два включения с интервалами 5 с'],['374','Сброс тормозного блока','60 с от начала импульса'],['380','Ориентация для входа','40° относительно горизонта'],['468','Индикация входа','0,05 g'],['500','Пик атмосферной перегрузки','11 g; около 25,30 км'],['578','Стабилизирующий парашют','6,401 км'],['615','Основной парашют','3,048 км'],['922','Приводнение','Спуск до контакта около 9,14 м/с']], [2,6.4,8.1])
        elif name=='PARAMETERS':
            table('Таблица 2 — Принятые игровые параметры [2; 4]',[
                ['Параметр','Значение','Происхождение'],['Радиус Кербина','600 000 м','Фиксированные параметры тела'],['Гравитационный параметр μ','3,5316·10¹² м³/с²','Фиксированные параметры тела'],['Период вращения','21 549,425 с','Параметры Кербина'],['Верхняя граница атмосферы','70 000 м','Параметры Кербина'],['Стартовая масса','11 901,21 кг','Опорная сборка и телеметрия'],['Капсула после отделения','792,71 кг','Опорный опыт 100 с'],['Начальный запас смеси','8500 кг','765 LF + 935 Ox, по 5 кг/ед.'],['Расход основного двигателя','65,524 кг/с','Фиксированный двигатель BDB'],['Удельный импульс у моря / вакуум','218 / 249 с','Конфигурация двигателя'],['Тяга у моря / вакуум','≈140,1 / 160 кН','Расход × g₀ × Isp'],['Тормозные двигатели','3 × 3,3 кН в вакууме','Конфигурация BDB'],['Время тормозного импульса','≈8,663 с','38,025 кг / 4,389 кг/с'],['Плотность у моря / масштаб','1,225 кг/м³ / 5600 м','Приближение модели'],['Поверхность расчёта','65,79 м ASL','Уровень опорного опыта']], [6.2,4.1,6.2])
        elif name=='KSP_TIMELINE':
            names={'liftoff_command':'Команда запуска','liftoff_detected':'Обнаружен отрыв','booster_cutoff':'Отсечка носителя','escape_tower_jettison':'Сброс башни','capsule_separation':'Отделение капсулы','apogee':'Апогей','retrofire':'Тормозной импульс','retropack_jettison':'Сброс тормозного блока','drogue_command':'Стабилизирующий парашют','main_parachute_command':'Основной парашют','landing_bag_command':'Посадочный амортизатор','touchdown':'Контакт с поверхностью'}
            rows=[['Событие','T+, с','ASL, км','Скорость, м/с']]
            for e in read_csv(EVENTS):
                if e['event'] in names:rows.append([names[e['event']],fmt(e['t_s']),fmt(float(e['altitude_m'])/1000,3),fmt(e['speed_m_s'])])
            table('Таблица 3 — Журнал основного полёта KSP [2]',rows,[7.1,2.4,3.2,3.8])
        elif name=='COMPARISON':
            table('Таблица 4 — Фиксированная модель и KSP, отсечка 125 с [2]',[
                ['Показатель','Модель','KSP / отклонение'],['Апогей ASL, км','152,092','161,094; ошибка −5,59 %'],['Время апогея, с','306,89','315,42'],['Время касания, с','817,81','758,56'],['Уровень поверхности ASL, м','65,79','223,56'],['Скорость перед контактом, м/с','5,86','Около 6,0 на спуске'],['RMSE высоты, км','9,010','3508 отсчётов'],['RMSE вертикальной скорости, м/с','142,52','3508 отсчётов']], [7.1,4,5.4])
        elif name=='EXPERIMENTS':
            table('Таблица 5 — Сохранённые дополнительные опыты [2]',[
                ['Опыт','Отсечка, с','Апогей, км','Смесь, кг','Пик, g'],['Опорный 100 с','100,04','41,200','6555,0','9,38'],['Архив 105 с','105,16','55,834','6890,5','10,18'],['Архив 115 с','115,12','92,917','7543,1','9,84'],['Основной 125 с','125,10','161,094','8197,4','10,65'],['По прогнозу апогея','127,68','189,889','8366,1','9,76'],['Повтор по прогнозу','127,96','189,960','8384,4','9,83']], [5.0,2.7,3,3.1,2.7])
        elif name=='HISTORY_COMPARISON':
            table('Таблица 6 — Сценарий NASA и основной игровой полёт [1; 2]',[
                ['Характеристика','Freedom 7, NASA','KSP, опыт 125 с'],['Тип траектории','Суборбитальная','Суборбитальная'],['Отсечка, T+с','142','125,10'],['Отделение, T+с','152','135,62'],['Апогей, км','187,49','161,094'],['Время апогея, T+с','311','315,42'],['Тормозной импульс, T+с','314','318,46'],['Стабилизирующий, T+с','578','570,94'],['Основной парашют, T+с','615','594,32'],['Контакт, T+с','922','758,56'],['Спуск перед контактом, м/с','Около 9,14','Около 6,0'],['Завершение','Приводнение','Посадка на сушу']], [6.5,5,5])
        elif name=='LOADS':
            table('Таблица 7 — Перегрузки по физическим этапам [1, с. 8–10; 2]',[
                ['Этап','NASA, g','KSP, g'],['Разгон носителем','6,2','4,37'],['Вход и атмосферное торможение','Около 11','8,39'],['Основной парашют','3–4','10,65'],['Удар при контакте','Не измерен в MR-3','Не рассчитывается моделью']], [8.2,4.1,4.2])
        elif name=='AERODYNAMICS':
            table('Таблица А.1 — Эффективные параметры сопротивления [2]',[
                ['Узел / стадия','Скорость, м/с','K, м²'],['Носитель, до множителя','100','1,94111'],['Носитель, до множителя','230','1,71037'],['Носитель, до множителя','330','3,71274'],['Носитель, до множителя','490','2,29087'],['Капсула','160','1,10571'],['Капсула','375','2,86989'],['Добавка стабилизирующего','—','1,06735'],['Добавка основного, начальная','—','40,24696'],['Добавка основного, полная','—','324,78613']], [8.4,4,4.1])
        else:raise ValueError(name)
    bibliography=[False]
    lines=[line.strip() for line in (FOLDER/'REPORT.md').read_text(encoding='utf-8').splitlines() if line.strip()]
    for index,line in enumerate(lines):
        line=line.strip()
        if not line:continue
        if line.startswith('# '):
            text=line[2:];bibliography[0]=text.startswith('СПИСОК');heading(text,1)
        elif line.startswith('## '):heading(line[3:],2)
        elif line.startswith('$$'):
            equation(line.strip('$'))
            doc.paragraphs[-1].paragraph_format.keep_with_next=index+1<len(lines) and lines[index+1].startswith('$$')
        elif line.startswith('!['):
            file,title=line[2:-1].split('|',1);picture(file,title)
        elif line.startswith('@'):special(line[1:])
        else:prose(line)
    # TOC uses the template's paragraph patterns and real editable PAGEREF fields.
    last=toc_anchor
    for text,level,name in toc:
        p=new('', 'toc1' if level==1 else 'toc2');body.remove(p._p);last.addnext(p._p);last=p._p
        r=p.add_run(text);p.add_run('\t')
        field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),f' PAGEREF {name} \\h ')
        fr=OxmlElement('w:r');ft=OxmlElement('w:t');ft.text='0';fr.append(ft);field.append(fr);p._p.append(field)
        p.paragraph_format.keep_with_next=False
    # Delete unused source illustrations and source-specific notes from the package.
    used=set(doc._element.xpath('//@r:embed')+doc._element.xpath('//@r:id'))
    for rid,rel in list(doc.part.rels.items()):
        if rel.reltype.endswith('/image') and rid not in used:doc.part.drop_rel(rid)
        if rel.reltype.endswith('/footnotes'):
            el=etree.fromstring(rel.target_part.blob)
            for note in list(el):
                if int(note.get(qn('w:id'),'0'))>0:el.remove(note)
            rel.target_part._blob=etree.tostring(el,xml_declaration=True,encoding='UTF-8',standalone=True)
    doc.core_properties.title='Моделирование суборбитального полёта Freedom 7 в Kerbal Space Program'
    doc.core_properties.author='Климов Артём Дмитриевич; Сучков Дмитрий Евгеньевич; Кутьин Александр Дмитриевич'
    doc.core_properties.last_modified_by='Команда «Поехали!»'
    doc.core_properties.subject='Проектная работа, МАИ, 2026'
    doc.core_properties.keywords='Freedom 7; Mercury-Redstone 3; KSP; kRPC; нормальная форма Коши'
    doc.core_properties.comments='Проект команды «Поехали!»: NASA, игровая телеметрия и фиксированная модель.'
    output=FOLDER/'Freedom7_Report.docx';doc.save(output)
    provenance={'template_sha256':hashlib.sha256(template.read_bytes()).hexdigest(),'main_telemetry_sha256':hashlib.sha256(RUN.read_bytes()).hexdigest(),'constants_sha256':hashlib.sha256((ROOT/'model/physics_constants.json').read_bytes()).hexdigest(),'main_run':'validation-20261213-222303','empirical_reference':'validation-20261210-163716','constants_version':'fixed-ksp-bdb-v1','source_nasa':'Results of the First U.S. Manned Suborbital Space Flight, June 6, 1961','figures':'NASA excerpts: printed pages 8, 10, 11; KSP images: team video; all quantitative game results: immutable CSV','template_design':'A4; Times New Roman; 14 pt body; 1.5 spacing; original margins, cover, logo and footers; adapted chapter structure'}
    (FOLDER/'source_data.json').write_text(json.dumps(provenance,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(output)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--template',type=Path,required=True);args=parser.parse_args()
    plots();build(args.template)
