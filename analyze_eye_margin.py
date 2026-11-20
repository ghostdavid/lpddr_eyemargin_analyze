import argparse
import csv
import hashlib
import html
import itertools
import json
import math
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path

X = []
MARGINS = ('Min Jitter_margin (ps)', 'Min Noise_margin (mV)')
F = []
FACTOR_COLUMNS = []
NOTES = []
RATE = 'Data Rate'
METADATA = {'Iteration', 'Folder', 'DQ Compliance Mask'}
RESULTS = set(MARGINS) | {'Min BER Eye Width (UI)', 'Min BER Eye Height (mV)'}
COLORS = ['#2563eb', '#e56b22', '#059669']
E = lambda s: html.escape(str(s), quote=True)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def level(v):
    if isinstance(v, tuple):
        return ' / '.join(level(x) for x in v)
    return f'{v:g}' if isinstance(v, (int, float)) else str(v)


def ordered(values):
    return sorted(set(values), key=lambda v: (0, v) if isinstance(v, (int, float)) else (1, level(v)))


def rate_groups(rows):
    if RATE not in X:
        return [('整体', rows)]
    return [(f'Data Rate {level(rate)}', [r for r in rows if r[RATE] == rate])
            for rate in ordered(r[RATE] for r in rows)]


def load(path, sweep_columns=None):
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f)
        headers = [h.strip() for h in next(reader, [])]
        names = [h for h in headers if h]
        check(len(names) == len(set(names)), '清理空格后存在重复表头')
        check('Iteration' in names, '缺少必需字段：Iteration')
        separator = next((i for i in range(3, len(headers)) if not headers[i]), len(headers))
        candidates = [h for h in headers[separator + 1:] if h]
        if candidates:
            Y = headers[3:separator]
        else:
            Y = [h for h in names if h in RESULTS]
            candidates = [h for h in names if ('>' in h or h == RATE) and h not in RESULTS | METADATA]
        check(Y, '未识别到眼图结果列')
        columns = sweep_columns or candidates
        if sweep_columns:
            check(len(columns) == len(set(columns)), 'sweep 参数重复')
            check(set(columns).issubset(names), '指定的 sweep 字段不存在')
            check(not set(columns) & (METADATA | set(Y)), '元数据或结果指标不能作为 sweep 参数')
        check(columns, '无法识别 sweep 参数，请用 --sweep-columns 指定列名')
        X[:] = columns
        rows = []
        for values in reader:
            if not values or not any(v.strip() for v in values):
                continue
            line_number = reader.line_num
            check(len(values) == len(headers), f'第 {line_number} 行列数与表头不一致')
            r = {k: v.strip() for k, v in zip(headers, values) if k}
            for k in X + Y + ['Iteration']:
                check(r[k] != '', f'第 {line_number} 行字段 {k} 为空')
            for k in X + Y:
                try:
                    value = float(r[k])
                except ValueError:
                    check(k not in Y, f'第 {line_number} 行字段 {k} 不是数值')
                else:
                    check(math.isfinite(value), f'第 {line_number} 行字段 {k} 为非有限数值')
                    r[k] = value
            rows.append(r)
    check(rows, '数据为空')
    for k in X:
        if any(isinstance(r[k], str) for r in rows):
            for r in rows:
                r[k] = level(r[k])
    FACTOR_COLUMNS.clear()
    NOTES.clear()
    for k in X:
        levels = {r[k] for r in rows}
        if len(levels) == 1:
            NOTES.append(f'固定参数：{k} = {level(rows[0][k])}')
        bound = None
        if len(levels) > 1 and k != RATE:
            for cols in FACTOR_COLUMNS:
                first = cols[0]
                if first != RATE and len({r[first] for r in rows}) == len(levels) == len({(r[first], r[k]) for r in rows}):
                    bound = cols
                    break
        if bound is None:
            FACTOR_COLUMNS.append([k])
        else:
            bound.append(k)
    F[:] = [' / '.join(cols) for cols in FACTOR_COLUMNS]
    for cols in FACTOR_COLUMNS:
        if len(cols) > 1:
            NOTES.append(f'参数 {" / ".join(cols)} 一一绑定，作为联合因子分析，无法拆分独立贡献；取值顺序与列名一致。')
            if all('length' in k.lower() for k in cols) and all(isinstance(r[k], float) for r in rows for k in cols):
                sums = {round(sum(r[k] for k in cols), 8) for r in rows}
                if len(sums) == 1:
                    NOTES.append(f'上述长度参数数值之和固定为 {level(next(iter(sums)))}，单位见源列名。')
    for r in rows:
        r['f'] = tuple(r[cols[0]] if len(cols) == 1 else tuple(r[k] for k in cols) for cols in FACTOR_COLUMNS)
    check(len({r['f'] for r in rows}) == len(rows), '存在重复配置，不能直接进行等权完整网格分解')
    return rows, Y


def decompose(rows, y):
    factors = [i for i in range(len(F)) if len({r['f'][i] for r in rows}) > 1]
    check(math.prod(len({r['f'][i] for r in rows}) for i in factors) == len(rows), '数据不是完整全因子网格')
    values = [r[y] for r in rows]
    mean = st.fmean(values)
    variance = st.pvariance(values)
    effects = {(): {(): mean}}
    parts = []
    for degree in range(1, len(factors) + 1):
        for sub in itertools.combinations(factors, degree):
            groups = defaultdict(list)
            for r in rows:
                groups[tuple(r['f'][i] for i in sub)].append(r[y])
            term = {}
            for key, vals in groups.items():
                lower = sum(effects[s][tuple(key[sub.index(i)] for i in s)]
                            for d in range(degree) for s in itertools.combinations(sub, d))
                term[key] = st.fmean(vals) - lower
            effects[sub] = term
            v = st.fmean(t * t for t in term.values())
            parts.append((sub, v, 100 * v / variance if variance else None))
    check(math.isclose(sum(v for _, v, _ in parts), variance, rel_tol=1e-9, abs_tol=1e-12), '方差合计校验失败')
    error = max(abs(sum(term[tuple(r['f'][i] for i in sub)] for sub, term in effects.items()) - r[y]) for r in rows)
    check(error < 1e-8, '全阶效应重构失败')
    return factors, parts, variance, error


def svg(body, height=330, width=720):
    return f'<div style="overflow-x:auto"><svg xmlns="http://www.w3.org/2000/svg" style="min-width:{width}px" viewBox="0 0 {width} {height}" role="img">{body}</svg></div>'


def text(x, y, value, size=12, anchor='start', color='#334155'):
    return f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" fill="{color}">{E(value)}</text>'


def line(x1, y1, x2, y2, color='#cbd5e1'):
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}"/>'


def circle(x, y, color, title='', radius=3):
    return f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{color}"><title>{E(title)}</title></circle>'


def percent(value):
    return f'{value:.2f}' if value == 0 or abs(value) >= .01 else f'{value:.2g}'


def bars(items):
    return '<dl class="bars">' + ''.join(
        f'<dt>{E(name)}</dt><dd><meter min="0" max="100" value="{v}"></meter> {percent(v)}%</dd>'
        for name, v in items) + '</dl>'


def chart_series(series, labels, unit, boxes=False):
    values = [v for _, groups in series for g in groups for v in g]
    lo, hi = min(values + [0]), max(values + [0])
    pad = (hi - lo) * .08 or 1
    lo, hi = lo - pad, hi + pad
    sy = lambda v: 260 - 205 * (v - lo) / (hi - lo)
    width = max(720, 180 + len(labels) * max(110, len(series) * 25))
    sx = lambda i: 120 + i * (width - 240) / max(1, len(labels) - 1)
    body = text(15, 18, unit)
    for t in range(6):
        v = lo + (hi - lo) * t / 5
        body += line(75, sy(v), width - 60, sy(v)) + text(68, sy(v) + 4, f'{v:.2f}', anchor='end')
    abbreviate = any(len(label) > 9 for label in labels)
    for i, label in enumerate(labels):
        body += text(sx(i), 285, f'L{i+1}' if abbreviate else label, anchor='middle')
    for j, (name, groups) in enumerate(series):
        color = COLORS[j % len(COLORS)]
        body += text(90, 325 + j * 22, name, color=color)
        points = []
        for i, vals in enumerate(groups):
            x = sx(i) + (j - (len(series) - 1) / 2) * (25 if boxes else 0)
            mean = st.fmean(vals)
            if boxes:
                q1, med, q3 = st.quantiles(vals, n=4, method='inclusive') if len(vals) > 1 else [vals[0]] * 3
                body += line(x, sy(min(vals)), x, sy(max(vals)), color)
                body += f'<rect x="{x-9}" y="{sy(q3)}" width="18" height="{max(1,sy(q1)-sy(q3))}" fill="{color}" fill-opacity=".2" stroke="{color}"/>'
                body += line(x-9, sy(med), x+9, sy(med), color)
                for n, v in enumerate(vals):
                    body += circle(x + ((n * 7) % 17 - 8), sy(v), color, f'{name}, {labels[i]}: {v:g}', 2)
            else:
                points.append(f'{x},{sy(mean)}')
                body += circle(x, sy(mean), color, f'{name}: {mean:.6g}', 4)
                body += text(x, sy(mean)-9, f'{mean:.3f}', anchor='middle', color=color)
        if not boxes:
            body += f'<polyline points="{" ".join(points)}" fill="none" stroke="{color}" stroke-width="2"/>'
    key = ('<details><summary>横轴取值对照</summary>' + table([{'编号':f'L{i+1}', '取值':v} for i,v in enumerate(labels)]) + '</details>') if abbreviate else ''
    return svg(body, 345 + max(0, len(series) - 1) * 22, width) + key


def heatmap(rows, i, j, y):
    aa = ordered(r['f'][i] for r in rows); bb = ordered(r['f'][j] for r in rows)
    cells = {(a,b): st.fmean(r[y] for r in rows if r['f'][i] == a and r['f'][j] == b) for a in aa for b in bb}
    lo, hi = min(cells.values()), max(cells.values())
    body = text(15, 18, f'{F[i]}（纵轴） × {F[j]}（横轴）')
    for n, b in enumerate(bb):
        body += text(270+n*145, 52, level(b), anchor='middle')
    for m, a in enumerate(aa):
        body += text(185, 100+m*65, level(a), anchor='end')
        for n, b in enumerate(bb):
            v = cells[a,b]; t = (v-lo)/(hi-lo) if hi != lo else .5
            color = f'rgb({int(235-180*t)},{int(245-90*t)},{int(255-110*t)})'
            body += f'<rect x="{200+n*145}" y="{70+m*65}" width="140" height="60" fill="{color}"/>'
            body += text(270+n*145, 105+m*65, f'{v:.4g}', anchor='middle')
    height = 110 + len(aa) * 65
    body += text(20, height - 15, f'单图独立色阶：浅→深 = {lo:.4f} → {hi:.4f}')
    return svg(body, height, max(720, 220 + len(bb) * 145))


def dominates(a, b):
    return all(a[y] >= b[y] for y in MARGINS) and any(a[y] > b[y] for y in MARGINS)


def scatter(rows, pareto):
    xmin, xmax = min(r[MARGINS[0]] for r in rows), max(r[MARGINS[0]] for r in rows)
    ymin, ymax = min(r[MARGINS[1]] for r in rows), max(r[MARGINS[1]] for r in rows)
    xmin, xmax = min(0, xmin)-.3, max(0, xmax)+.3
    ymin, ymax = min(0, ymin)-1, max(0, ymax)+1
    sx = lambda x: 85 + (x-xmin)/(xmax-xmin)*560
    sy = lambda y: 330 - (y-ymin)/(ymax-ymin)*275
    body = text(15, 20, 'Noise (mV)；空心圆圈标注分组内 Pareto 点')
    for n in range(6):
        x = xmin+(xmax-xmin)*n/5; y = ymin+(ymax-ymin)*n/5
        body += line(sx(x),55,sx(x),330) + text(sx(x),350,f'{x:.2f}',anchor='middle')
        body += line(85,sy(y),645,sy(y)) + text(78,sy(y)+4,f'{y:.2f}',anchor='end')
    body += line(sx(0),55,sx(0),330,'#111827') + line(85,sy(0),645,sy(0),'#111827')
    groups = rate_groups(rows)
    colors = {r['Iteration']: COLORS[i % len(COLORS)] for i, (_, group) in enumerate(groups) for r in group}
    for r in rows:
        x,y = sx(r[MARGINS[0]]),sy(r[MARGINS[1]])
        color = colors[r['Iteration']]
        body += circle(x,y,color,f'Iteration {r["Iteration"]}; Jitter {r[MARGINS[0]]}; Noise {r[MARGINS[1]]}',4)
        if r['Iteration'] in pareto:
            body += f'<circle cx="{x}" cy="{y}" r="8" stroke="{color}" fill="none"/>'
    body += text(350,378,'Jitter (ps)',anchor='middle')
    for n, (name, _) in enumerate(groups):
        body += text(90, 405 + n * 22, name, color=COLORS[n % len(COLORS)])
    return svg(body, 425 + (len(groups) - 1) * 22)


def table(rows, columns=None):
    if not rows:return '<p>无数据</p>'
    columns = columns or list(rows[0])
    def cell(c, v):
        numeric = isinstance(v, (int, float))
        value = percent(v) if numeric and c.endswith(' (%)') else f'{v:.6g}' if isinstance(v, float) else '不适用' if v is None else v
        return f'<td class="{"num" if numeric else "label"}">{E(value)}</td>'
    return '<div class="table"><table><thead><tr>' + ''.join(f'<th scope="col">{E(c)}</th>' for c in columns) + '</tr></thead><tbody>' + ''.join('<tr>'+''.join(cell(c,r.get(c,"")) for c in columns)+'</tr>' for r in rows)+'</tbody></table></div>'


EXPORT_COLUMNS = {
    'effect_decomposition.csv': ['范围', '指标', '效应项', '阶数', '方差', '贡献率 (%)'],
    'factor_contributions.csv': ['范围', '指标', '参数', '主效应 (%)', '总效应 (%)', '交互均分贡献 (%)'],
    'level_statistics.csv': ['范围', '指标', '参数', '取值', '样本数', '均值', '中位数', '最小值', '最大值', '总体标准差', '各取值均值极差'],
    'pair_means.csv': ['范围', '指标', '参数1', '取值1', '参数2', '取值2', '样本数', '平均值'],
}


def write_csv(path, rows, fallback=None):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        columns = list(rows[0]) if rows else (fallback or EXPORT_COLUMNS[path.name])
        writer = csv.DictWriter(f,fieldnames=columns);writer.writeheader();writer.writerows(rows)


def analyze(input_path, sweep_columns=None):
    source = Path(input_path).resolve(); out = source.parent / source.stem
    rows, Y = load(source, sweep_columns)
    check(len({r['Iteration'] for r in rows}) == len(rows), 'Iteration 不唯一')
    groups = rate_groups(rows)
    scopes = [('整体',rows)] + (groups if RATE in X else [])
    effect_rows=[];factor_rows=[];stats_rows=[];pair_rows=[];summary=[];selected=[];checks=[];sections=[];pareto_ids=set()
    margins = [y for y in MARGINS if y in Y]
    joint = len(margins) == 2
    def tag(*metrics):
        return 'data-metrics="' + ' '.join(str(Y.index(y)) for y in metrics) + '"'
    scope_key = 'Data Rate' if RATE in X else '范围'
    common = [scope_key, '记录数', 'CSV Pass', 'CSV Fail', 'CSV 其他']
    def summary_keys(y):
        return [f'{y} {label}' for label in ('最小', '平均', '最大')]
    optimal_columns = ['Iteration', '类型'] + X + margins + ['DQ Compliance Mask']
    for group_name, group in groups:
        counts=Counter(r.get('DQ Compliance Mask','未知') for r in group)
        summary.append({('Data Rate' if RATE in X else '范围'):group[0][RATE] if RATE in X else group_name,'记录数':len(group),'CSV Pass':counts['Pass'],'CSV Fail':counts['Fail'],'CSV 其他':len(group)-counts['Pass']-counts['Fail'],**({'两裕量均非负':sum(all(r[y]>=0 for y in margins) for r in group)} if joint else {}),**{f'{y} {s}': fn(r[y] for r in group) for y in Y for s,fn in [('最小',min),('平均',st.fmean),('最大',max)]}})
        frontier=[r for r in group if not any(dominates(other,r) for other in group)] if joint else []
        pareto_ids.update(r['Iteration'] for r in frontier)
        for r in group:
            labels=[]
            for y in margins:
                if r[y] == max(q[y] for q in group):labels.append(y+' 最优')
            if r in frontier:labels.append('Pareto')
            if labels:selected.append({'Iteration':r['Iteration'],'类型':'; '.join(labels),**{k:r[k] for k in X+margins},'DQ Compliance Mask':r.get('DQ Compliance Mask','未知')})
    for scope, group in scopes:
        section=f'<section id="scope{len(sections)}"><h2>{E(scope)}：贡献与取值统计</h2>'
        for y in Y:
            factors,parts,variance,error=decompose(group,y)
            checks.append({'scope':scope,'metric':y,'rows':len(group),'variance':variance,'reconstruction_max_error':error})
            for sub,v,pct in parts:
                effect_rows.append({'范围':scope,'指标':y,'效应项':' × '.join(F[i] for i in sub),'阶数':len(sub),'方差':v,'贡献率 (%)':pct})
            current=[]
            for i in factors:
                main_v=sum(v for s,v,p in parts if s==(i,));total_v=sum(v for s,v,p in parts if i in s);allocated=sum(v/len(s) for s,v,p in parts if i in s)
                item={'范围':scope,'指标':y,'参数':F[i],**{name:100*v/variance if variance else None for name,v in [('主效应 (%)',main_v),('总效应 (%)',total_v),('交互均分贡献 (%)',allocated)]}}
                current.append(item);factor_rows.append(item)
            if variance:check(abs(sum(r['交互均分贡献 (%)'] for r in current)-100)<1e-7,'分摊贡献合计失败')
            section+=f'<div {tag(y)}><h3>{E(y)}</h3><p>主效应反映单独作用；总效应含全部相关交互；均分贡献把每项交互平均分给参与参数。</p>'
            section+=f'<h4 id="rank-{len(sections)}-{Y.index(y)}">交互均分贡献（%）</h4>'
            label = '交互均分贡献 (%)'
            section += bars(sorted([(r['参数'], r[label]) for r in current], key=lambda p: -p[1])) if variance else '<p>指标无变化，不能计算贡献占比。</p>'
            section += '<details><summary>对照三种贡献口径</summary>' + table(current,['参数','主效应 (%)','总效应 (%)',label]) + '</details>'
            interactions = [(' × '.join(F[i] for i in s),p) for s,v,p in sorted(parts,key=lambda p:-p[1]) if len(s)>1 and p is not None][:8]
            section+='<h4>主要交互效应（最多 8 项）</h4>'+(bars(interactions) if interactions else '<p>无可用交互效应。</p>')
            for i in factors:
                levels=sorted({r['f'][i] for r in group}); grouped=[[r[y] for r in group if r['f'][i]==v] for v in levels]
                check(sum(map(len,grouped))==len(group),'分组计数错误')
                spread=max(map(st.fmean,grouped))-min(map(st.fmean,grouped))
                for v,vals in zip(levels,grouped):
                    stats_rows.append({'范围':scope,'指标':y,'参数':F[i],'取值':level(v),'样本数':len(vals),'均值':st.fmean(vals),'中位数':st.median(vals),'最小值':min(vals),'最大值':max(vals),'总体标准差':st.pstdev(vals),'各取值均值极差':spread})
            if scope!='整体' or RATE not in X:
                pair_count = len(factors) * (len(factors) - 1) // 2
                section+=f'<details><summary>全部参数对的均值热力图（{pair_count} 对）</summary><p>每格对其余参数等权取平均；色阶各图独立，请比较标注数值。</p><div class="grid">'
                for i,j in itertools.combinations(factors,2):
                    section+='<div class="card">'+heatmap(group,i,j,y)+'</div>'
                    for a in sorted({r['f'][i] for r in group}):
                        for b in sorted({r['f'][j] for r in group}):
                            vals=[r[y] for r in group if r['f'][i]==a and r['f'][j]==b]
                            pair_rows.append({'范围':scope,'指标':y,'参数1':F[i],'取值1':level(a),'参数2':F[j],'取值2':level(b),'样本数':len(vals),'平均值':st.fmean(vals)})
                section+='</div></details>'
            section+='</div>'
        sections.append(section+'</section>')
    plots='<section id="levels"><h2>参数取值趋势与分布</h2><p>参数名称和单位沿用 CSV 表头；联合因子取值顺序与列名一致。均值曲线对其他参数取平均；类别水平的连线仅辅助阅读，不表示连续变化。箱体为 Q1–Q3、横线为中位数、须为最小至最大值。散点是原始观测，不是重复测量误差。</p>'
    for y in Y:
        plots+=f'<div {tag(y)}><h3>{E(y)}</h3><div class="grid">'
        for i, cols in enumerate(FACTOR_COLUMNS):
            if cols == [RATE] or len({r['f'][i] for r in rows}) < 2:
                continue
            levels=ordered(r['f'][i] for r in rows)
            series=[(name, [[r[y] for r in group if r['f'][i]==v] for v in levels]) for name, group in groups]
            plots+=f'<div class="card"><h4>{E(F[i])}：均值</h4>'+chart_series(series,list(map(level,levels)),y)+'</div>'
            plots+=f'<div class="card"><h4>{E(F[i])}：分布</h4>'+chart_series(series,list(map(level,levels)),y,True)+'</div>'
        plots+='</div></div>'
    plots+='</section>'
    findings=[]
    finding_items=[]
    for idx, (scope, group) in enumerate(scopes):
        finding_items.append(f'<h3>{E(scope)}</h3><ul>')
        for yi, y in enumerate(Y):
            label = '交互均分贡献 (%)'
            fr = [r for r in factor_rows if r['范围'] == scope and r['指标'] == y]
            shares = [r[label] for r in fr if r[label] is not None]
            if shares:
                peak = max(shares)
                leaders = '、'.join(r['参数'] for r in fr if math.isclose(r[label], peak, rel_tol=1e-12))
                conclusion = f'交互均分贡献最高：{leaders}（{percent(peak)}%）'
            else:
                conclusion = '指标无变化，贡献率不适用' if fr else '没有可变因子，不作排名'
            findings.append(f'{scope} / {y}：{conclusion}')
            finding_items.append(f'<li {tag(y)}><strong>{E(y)}</strong>：{E(conclusion)} · <a href="#rank-{idx}-{yi}">贡献明细</a></li>')
        finding_items.append('</ul>')
    content='''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>眼图裕量扫描分析</title><style>body{font-family:system-ui,"Microsoft YaHei",sans-serif;margin:0;background:#f1f5f9;color:#172033;line-height:1.65}main{max-width:1440px;margin:auto;padding:24px}section,header{background:white;border-radius:12px;padding:24px;margin:18px 0}h1,h2,h3{color:#12365b}nav{display:flex;flex-wrap:wrap;gap:16px}a{color:#2563eb}svg{width:100%;height:auto;max-width:850px;display:block}svg text{font-family:system-ui,"Microsoft YaHei",sans-serif}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,550px),1fr));gap:16px}.card{border:1px solid #dce4ee;padding:12px;border-radius:8px;min-width:0}.table{overflow-x:auto}table{border-collapse:collapse;font-size:13px;width:100%}th,td{padding:8px;border:1px solid #dde5ef;text-align:left;white-space:nowrap}th{background:#eef4fa}summary{cursor:pointer;font-weight:bold;padding:16px}code{overflow-wrap:anywhere}.note{border-left:4px solid #e99b24;padding:12px;background:#fff8e8}th,td.label{white-space:normal;overflow-wrap:anywhere}td.num{text-align:right;font-variant-numeric:tabular-nums}.bars dt,h3,h4,li,label{overflow-wrap:anywhere}.bars dd{margin:0 0 .6rem;font-variant-numeric:tabular-nums}.bars meter{width:min(70%,34rem)}@media(max-width:640px){main,section,header{padding:12px}nav{gap:8px}.card{overflow:auto}.card svg{min-width:540px}}[hidden]{display:none!important}
.layout{display:grid;grid-template-columns:clamp(200px,19vw,290px) minmax(0,1fr);max-width:1750px;margin:auto}
main{min-width:0;margin:0}.outline{position:sticky;top:0;align-self:start;background:white;z-index:2;border:1px solid #dde5ef;border-radius:10px}
.outline nav{display:block;max-height:calc(100vh - 5rem);overflow:auto;padding:0 1rem 1rem}.outline a{display:block;padding:.25rem .4rem;overflow-wrap:anywhere}.outline .sub{font-size:.88rem;padding-left:1.25rem}.outline a:focus-visible,.outline a:hover{background:#eef4fa}
@media(max-width:850px){.layout{display:block}.outline nav{max-height:50vh}section,h3,h4{scroll-margin-top:4rem}}
@media print{.layout{display:block}.outline{display:none}}
</style></head><body><div class="layout">'''
    chapters = [('filters','显示指标'), ('summary','关键结论'), ('optimal','优选配置'), ('levels','取值趋势与分布')]
    chapters.extend((f'scope{i}', f'{scope}：贡献与取值统计') for i,(scope,_) in enumerate(scopes))
    chapters.append(('method','方法、限制与下载'))
    content += '<details class="outline" open><summary>报告目录</summary><nav aria-label="报告目录">' + ''.join(
        f'<div><a href="#{anchor}">{E(label)}</a></div>' for anchor,label in chapters) + '</nav></details><main>'
    content+=f'<header><h1>眼图裕量扫描分析</h1><p>LPDDR 眼图裕量分析工具 · v2026.11.20</p><p>输入：{E(source.name)} · {len(rows)} 组配置 · {len(Y)} 项眼图结果</p></header>'
    controls = ''.join(f'<label><input type="checkbox" value="{i}" checked> {E(y)}</label> ' for i,y in enumerate(Y))
    content += '<section id="filters"><h2>显示指标</h2>' + controls + '<p id="empty" hidden>未选择指标。勾选上方指标即可查看结论与图表。</p></section>'
    notes = NOTES + (['速率间差异不能替代固定速率下的参数优化分析。Data Rate 单位沿用源文件，未注明时不自行假定。'] if RATE in X else ['无 Data Rate 列，按整体分析；rate_summary.csv 保存整体摘要。']) + ['贡献率仅针对当前扫描范围，不能外推。']
    sweep_rows = [{'参数': k, '扫描值': '、'.join(str(v)[:-2] if isinstance(v, float) and str(v).endswith('.0') else str(v)
                                             for v in ordered(r[k] for r in rows))} for k in X]
    content+='<section id="summary"><h2>关键结论</h2><details><summary>核对扫描参数与取值</summary>'+table(sweep_rows)+'</details><p>以下排名仅解释本次扫描中的指标差异，不代表因果关系。联合因子的贡献不能拆给单列。</p>' + ''.join(finding_items)+'<div class="note">'+''.join(f'<p>{E(s)}</p>' for s in notes)+'</div><h3>输入文件中的合规状态</h3><p>各项均为配置数，分母为本行记录数。其他包括缺失或非 Pass / Fail 状态。</p>'+table(summary,common)
    for y in Y:
        content += f'<div {tag(y)}><h3>{E(y)}</h3>' + table(summary,[scope_key]+summary_keys(y))+'</div>'
    if joint:
        content += f'<div {tag(*margins)}>' + '<h3>双裕量均非负的配置数</h3><p>这不是合规通过数。散点图中的圆圈表示组内 Pareto 配置。</p>' + table(summary,[scope_key,'记录数','两裕量均非负']) + scatter(rows,pareto_ids) + '</div>'
    content += '</section><section id="optimal"><h2>优选配置</h2><p>只比较同组已扫描配置；单项最大值保留并列项，不代表通过合规检查。</p>'
    for y in margins:
        best = [r for r in selected if y+' 最优' in r['类型'].split('; ')]
        content += f'<div {tag(y)}><h3>{E(y)}：分组内最大值配置</h3>'+table(best,['Iteration']+X+[y])+'</div>'
    if joint:
        content += f'<div {tag(*margins)}><h3>双裕量 Pareto 配置</h3><p>同组内没有其他配置在两项裕量上均不差且至少一项更好。</p>'+table([r for r in selected if 'Pareto' in r['类型'].split('; ')],optimal_columns)+'</div>'
    if not margins:
        content += '<p>未指定这些指标的优选方向。</p>'
    content += '</section>'+plots+''.join(sections)
    download_labels = {'effect_decomposition.csv':'各阶效应的方差与占比','factor_contributions.csv':'按因子对照三种贡献率','level_statistics.csv':'各参数取值的统计量','pair_means.csv':'参数对各组合的平均值','rate_summary.csv':'分组记录数与指标范围','optimal_configurations.csv':'按 Iteration 回查优选配置'}
    exports={'effect_decomposition.csv':effect_rows,'factor_contributions.csv':factor_rows,'level_statistics.csv':stats_rows,'pair_means.csv':pair_rows,'rate_summary.csv':summary,'optimal_configurations.csv':selected}
    content+='<section id="method"><h2>方法、限制与下载</h2><p>对完整离散网格采用等权功能 ANOVA：f = 总均值 + 各主效应 + 各阶交互。每项效应通过条件均值减去全部低阶效应计算；正交效应的均方为方差贡献。主效应与全部独立交互项合计 100%；总效应会重复计入交互，不可相加。交互均分贡献将 k 阶交互平均分配给 k 个参与因子，合计 100%，是约定而非唯一物理归因。</p><p>没有重复测量，不提供 p 值、制造波动置信区间或因果保证。总体标准差采用除以 N 的定义。箱线图反映其他参数的扫描差异。CSV Pass/Fail 和“两裕量均非负”分别统计，不能将后者当作完整合规规则。零方差时贡献率不适用，CSV 留空。</p><p>脚本仅依赖 Python 3 标准库；HTML 内嵌 SVG，无远程资源，可离线打开。图上原始散点可悬停查看数值。</p><pre><code>python3 analyze_eye_margin.py "输入.csv"\n# 输出：输入.csv 所在目录的 输入/ 文件夹</code></pre><ul>'+''.join(f'<li><a href="{name}">{name}</a> — {download_labels[name]}</li>' for name in exports)+'</ul><h3>数值核验</h3>'+''.join(f'<div {tag(y)}>'+table([r for r in checks if r['metric']==y])+'</div>' for y in Y)+f'<p>输入 SHA-256：<code>{hashlib.sha256(source.read_bytes()).hexdigest()}</code></p></section></main>'
    content += '''</div><script>
const outline=document.querySelector('.outline');
const narrow=matchMedia('(max-width:850px)');
function sizeOutline(){outline.open=!narrow.matches;}
sizeOutline();narrow.addEventListener('change',sizeOutline);
for(const chapter of outline.querySelectorAll('nav > div')){
    const section=document.getElementById(chapter.firstElementChild.hash.slice(1));
    section.querySelectorAll('h3').forEach((heading,i)=>{
        heading.id=section.id+'-heading-'+i;
        const link=document.createElement('a');link.className='sub';link.href='#'+heading.id;
        link.textContent=heading.textContent;
        const group=heading.closest('[data-metrics]');if(group)link.dataset.metrics=group.dataset.metrics;
        chapter.append(link);
    });
}
outline.addEventListener('click',event=>{if(narrow.matches && event.target.closest('a'))outline.open=false;});
const filters=document.querySelector("#filters");filters.addEventListener("change",()=>{const visible=new Set(Array.from(filters.querySelectorAll("input:checked"),el=>el.value));document.querySelector("#empty").hidden=visible.size!==0;for(const el of document.querySelectorAll("[data-metrics]")){el.hidden=!el.dataset.metrics.split(" ").every(id=>visible.has(id));}});</script></body></html>'''
    out.mkdir(parents=True,exist_ok=True)
    for name,data in exports.items():write_csv(out/name,data,optimal_columns if name == 'optimal_configurations.csv' else None)
    (out/'report.html').write_text(content,encoding='utf-8')
    return {'rows':len(rows),'output':str(out),'checks':checks,'findings':findings,'selected_iterations':[r['Iteration'] for r in selected]}


def main():
    parser = argparse.ArgumentParser(description='完整离散扫描网格的眼图裕量分析（仅标准库）')
    parser.add_argument('input', help='输入 CSV；输出到输入旁的同名无 .csv 扩展名文件夹')
    parser.add_argument('--sweep-columns', nargs='+', metavar='COLUMN', help='显式指定 sweep 列名，含空格的列名须加引号')
    args = parser.parse_args()
    print(json.dumps(analyze(args.input, args.sweep_columns), ensure_ascii=False, indent=2))


if __name__=='__main__':
    main()
