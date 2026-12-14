'use strict';
const $ = id => document.getElementById(id);
const icons = {
  chip:'<rect x="5" y="5" width="14" height="14" rx="3"/><path d="M9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3"/>',
  network:'<circle cx="12" cy="5" r="3"/><circle cx="5" cy="18" r="3"/><circle cx="19" cy="18" r="3"/><path d="m6 15 5-7m2 0 5 7M8 18h8"/>',
  dna:'<path d="M4 3c0 13 16 5 16 18M20 3C20 16 4 8 4 21M5 6h14M8 9h8m-8 6h8m-11 3h14"/>',
  earth:'<circle cx="12" cy="12" r="10"/><ellipse cx="12" cy="12" rx="4.5" ry="10"/><path d="M2 12h20M5 5q7 4 14 0M5 19q7-4 14 0"/>',
  atom:'<ellipse cx="12" cy="12" rx="11" ry="4" transform="rotate(45 12 12)"/><ellipse cx="12" cy="12" rx="11" ry="4" transform="rotate(-45 12 12)"/><circle cx="12" cy="12" r="1"/>',
  chart:'<path d="M3 3v18h18M7 15l5-6 3 3 6-8M16 4h5v5"/>',
  search:'<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/>',
  down:'<path d="m6 9 6 6 6-6"/>',
  sort:'<path d="M7 4v16m-4-4 4 4 4-4M17 20V4m-4 4 4-4 4 4"/>',
  help:'<circle cx="12" cy="12" r="9"/><path d="M9 9a3 3 0 1 1 5 2c-1 1-2 1-2 3m0 3v.1"/>',
  calendar:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 10h18"/>',
  file:'<path d="M5 3h9l5 5v13H5ZM14 3v6h5M9 13h6m-6 4h4"/>',
  save:'<path d="M6 3h12a1 1 0 0 1 1 1v17l-7-5-7 5V4a1 1 0 0 1 1-1Z"/>',
  external:'<path d="M14 4h6v6m0-6L10 14m0-9H4v15h15v-6"/>',
  close:'<path d="m6 6 12 12M6 18 18 6"/>'
};
function node(tag, text, cls) {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (cls) e.className = cls;
  return e;
}
function icon(name, size = 18) {
  const i = node('i');
  // Only static, local SVG definitions are inserted as markup.
  i.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" width="'+size+'" height="'+size+'">'+icons[name]+'</svg>';
  return i;
}
document.querySelectorAll('[data-icon]').forEach(e => e.replaceWith(icon(e.dataset.icon)));
for (const [name, title, term] of [
  ['chip','人工智能','Artificial Intelligence'],
  ['network','计算机网络','Computer Networks'],
  ['dna','基因编辑','Gene Editing'],
  ['atom','量子物理','Quantum Physics'],
  ['earth','气候变化','Climate Change'],
  ['chart','行为经济学','Behavioral Economics']
]) {
  const b = button('', () => navigate({q:term, field:'all', page:null,sort:null,scope:null}), 'subject');
  const label = node('span');
  label.append(node('strong',title),node('small',term));
  b.append(icon(name,27),label,icon('search',17));
  $('subjects').append(b);
}
function button(text, action, cls) {
  const b = node('button', text, cls);
  b.type = 'button';
  b.onclick = action;
  return b;
}
const dialog = document.querySelector('dialog');
const saved = new Map();
try {
  for (const entry of JSON.parse(localStorage.getItem('paperlens.saved') || '[]')) saved.set(entry.id,entry);
} catch {}
let timer;
function toast(text) {
  clearTimeout(timer);
  $('toast').textContent = text;
  $('toast').hidden = false;
  timer = setTimeout(() => $('toast').hidden = true, 2100);
}
const state = () => new URLSearchParams(location.search);
function navigate(changes, scroll = false) {
  const p = state();
  for (const [name,value] of Object.entries(changes)) {
    if (!value) p.delete(name);
    else p.set(name,value);
  }
  history.pushState(null,'',p.size ? '/?'+p : '/');
  load(scroll);
}
async function get(url, timeout=5000) {
  const ctrl = new AbortController();
  const cancel = setTimeout(() => ctrl.abort(),timeout);
  try {
    const response = await fetch(url,{signal:ctrl.signal});
    const data = await response.json();
    if (!response.ok) throw Object.assign(new Error(data.message || '服务器暂时不可用'),{data});
    return data;
  } catch (e) {
    if (ctrl.signal.aborted) throw new Error('检索超时，请重试');
    if (e instanceof TypeError || e instanceof SyntaxError) throw new Error('无法连接检索服务，请检查网络');
    throw e;
  } finally { clearTimeout(cancel); }
}
function metadata(item, full=false) {
  const row = node('div',undefined,'meta');
  row.append(node('span', item.year || '年份未知','year'),
    node('span', (!full && item.authors.length > 4 ? item.authors.slice(0,4).join(', ')+' 等' : item.authors.join(', ')) || '作者未知'),
    node('span', item.venue || '刊物未知'));
  return row;
}
function saveButton(item) {
  const active = saved.has(item.id);
  const label = active ? '取消收藏' : '收藏文献';
  const b = button('',() => {
    if (active) saved.delete(item.id);
    else saved.set(item.id,item);
    try {
      localStorage.setItem('paperlens.saved',JSON.stringify([...saved.values()]));
    } catch {
      if (active) saved.set(item.id,item);
      else saved.delete(item.id);
      toast('浏览器无法保存收藏，请检查存储权限或容量');
      return;
    }
    toast(active ? '已取消收藏' : '已加入我的收藏');
    if (state().has('saved') && !saved.size) navigate({page:null});
    else if (state().has('saved')) load();
    else b.replaceWith(saveButton(item));
  },'icon'+(active ? ' active':''));
  b.setAttribute('aria-label',label);
  b.setAttribute('aria-pressed',active);
  b.title = label;
  b.append(icon('save',20));
  return b;
}
function entry(item) {
  const row = node('article');
  const badge = node('div',undefined,'paperIcon');
  badge.append(icon('file',24));
  const info = node('div',undefined,'info');
  const title = node('h3');
  title.append(button(item.title,() => detail(item)));
  info.append(title,metadata(item));
  if (item.abstract) info.append(node('p',item.abstract,'blurb'));
  const line = node('div',undefined,'origin');
  for (const source of item.sources || [item.source]) line.append(node('span',source));
  if (item.doi) line.append(node('small','DOI '+item.doi));
  info.append(line);
  row.append(badge,info,saveButton(item));
  return row;
}
function modal(title) {
  const h = node('h2',title);
  h.id = 'dialogTitle';
  $('body').replaceChildren(h);
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
}
let dialogVersion = 0;
async function detail(record) {
  const ver = ++dialogVersion;
  modal('正在读取文献…');
  try {
    const item = typeof record.id === 'string' || state().has('saved')
      ? record : await get('/api/papers/'+record.id);
    if (!dialog.open || ver !== dialogVersion) return;
    modal(item.title);
    const actions = node('div',undefined,'actions');
    if (item.url && /^https:\/\//i.test(item.url)) {
      const link = node('a','访问出版页面','primary');
      link.href = item.url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.append(icon('external',16));
      actions.append(link);
    }
    actions.append(button('返回列表',() => dialog.close(),'outline'));
    $('body').append(metadata(item,true),node('h3',item.sources ? '摘要' : '摘要与导读'),
      node('p',item.abstract || '数据源未提供摘要，可前往出版页面查看。'),
      node('h3','文献来源'),node('p',[...(item.sources || [item.source]),item.doi ? 'DOI '+item.doi : item.sourceId].filter(Boolean).join('  /  ')),actions);
  } catch (e) {
    if (dialog.open && ver === dialogVersion) {
      modal(e.message);
      $('body').append(button('重试',() => detail(record),'outline'));
    }
  }
}
dialog.querySelector('.close').onclick = () => dialog.close();
dialog.onclose = () => dialogVersion++;
dialog.onclick = e => {
  const rect = dialog.getBoundingClientRect();
  if (e.target === dialog && (e.clientX < rect.left || e.clientX > rect.right || e.clientY < rect.top || e.clientY > rect.bottom)) dialog.close();
};
$('help').onclick = () => {
  modal('使用指南');
  for (const [title,desc] of [
    ['联网检索','提交后并行查询多个学术索引。可输入完整论文题名、作者或主题。部分中文主题会转换为英文，实际检索词显示在结果上方。'],
    ['结果范围','各来源最多取前 40 条，按 DOI 和题名去重。页面显示本次合并数量，不代表全网总数。短时间内翻页或重复检索可能使用缓存。'],
    ['筛选与排序','根据需要限定题名、作者或摘要，年份可只填一端。指定摘要时，未提供摘要的文献可能被排除。'],
    ['查看与收藏','点击题名查看详情及可用的原文链接。书签图标将文献快照保存到当前浏览器，清除浏览器数据会移除收藏。'],
    ['更多来源','可用结果页下方的链接继续搜索。部分出版物的全文需要机构权限。若外部服务全部不可用，可以单独查阅课程样本。']
  ]) $('body').append(node('h3',title),node('p',desc));
};
function empty(message, label, action) {
  const box = node('div',undefined,'empty');
  box.append(node('p',message));
  if (label) box.append(button(label,action,'outline'));
  $('list').replaceChildren(box);
}
function pagination(page,total) {
  if (total <= 1) return;
  function pageButton(n,title) {
    const btn = button(title,() => navigate({page:n},true),n === page ? 'current' : '');
    if (n === page) btn.setAttribute('aria-current','page');
    if (n < 1 || n > total) btn.disabled = true;
    $('pages').append(btn);
  }
  pageButton(page-1,'上一页');
  const first = Math.min(Math.max(1,page-2),Math.max(1,total-4));
  for (let n=first;n<=Math.min(total,first+4);n++) pageButton(n,n);
  pageButton(page+1,'下一页');
}
let version = 0;
function moreSearch(q) {
  const extra = $('continue');
  extra.replaceChildren();
  if (!q) return;
  extra.append(node('span','继续搜索'));
  for (const [title, base] of [
    ['Google 学术','https://scholar.google.com/scholar?q='],
    ['百度学术','https://xueshu.baidu.com/s?wd='],
    ['Semantic Scholar','https://www.semanticscholar.org/search?q=']
  ]) {
    const link = node('a',title);
    link.href = base + encodeURIComponent(q);
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.append(icon('external',14));
    extra.append(link);
  }
}
function showSources(data,q) {
  const el = $('sources');
  el.replaceChildren();
  if (data.successes.length) {
    el.append(node('span',data.successes.join('、')+' · '+(data.cached ? '缓存于 ' : '检索于 ')+
      new Date(data.fetchedAt).toLocaleTimeString('zh-CN')));
  }
  if (data.effectiveQuery !== q) el.append(node('span','检索词 '+data.effectiveQuery));
  if (data.failures.length) el.append(node('span',data.failures.join('、')+' 暂不可用','warning'));
}
async function load(scroll = false) {
  const v = ++version;
  const p = state();
  const fav = p.has('saved');
  const q = p.get('q') || '';
  const local = p.get('scope') === 'local';
  p.delete('scope');
  const from = p.get('from'), to = p.get('to');
  $('home').classList.toggle('on',!fav);
  $('saves').classList.toggle('on',fav);
  $('q').value = q;
  $('field').value = p.get('field') || 'all';
  $('sort').value = p.get('sort') || (q ? 'relevance' : 'year');
  $('sort').querySelector('[value=relevance]').hidden = !q;
  $('filters').hidden = fav;
  document.querySelector('.hero').hidden = fav;
  $('results').classList.toggle('saved',fav);
  $('discover').hidden = fav || !!q;
  $('results').hidden = !fav && !q;
  document.title = (fav ? '我的收藏' : q || '全球学术论文检索')+' · PaperLens';
  if (!fav && !q) return;
  $('start').value = from || '';
  $('end').value = to || '';
  $('years').querySelector('span').textContent = from || to ? (from || '不限')+' – '+(to || '不限') : '全部年份';
  $('heading').textContent = fav ? '我的收藏' : local ? '课程样本' : '联网检索';
  $('sources').replaceChildren();
  moreSearch(fav ? '' : q);
  if (local) $('sources').append(node('span','仅查本地课程样本'),button('切回联网检索',()=>navigate({scope:null,page:null})));
  $('total').textContent = '';
  $('pages').replaceChildren();
  $('hint').hidden = true;
  if (scroll) $('results').scrollIntoView();
  const waiting = setTimeout(() => { if (v === version) empty(local ? '正在读取样本…' : '正在并行检索学术文献…'); },120);
  try {
    let data;
    if (fav) {
      const items = [...saved.values()].reverse();
      const page = Math.min(Math.max(1,Number(p.get('page')) || 1),Math.ceil(items.length/10) || 1);
      data = {items:items.slice((page-1)*10,page*10),total:items.length,page,pageSize:10};
    } else {
      data = local ? await get('/api/papers?'+p) : await get('/api/search?'+p,15000);
    }
    if (v !== version) return;
    if (!fav && !local) showSources(data,q);
    $('total').textContent = (fav || local ? '共 ' : '本次合并 ')+data.total+' 篇';
    if (!data.items.length) {
      if (fav) empty('暂无收藏，点击文献右侧的书签即可收藏。','浏览文献',() => location.assign('/'));
      else if (data.total) empty('该页没有文献','回到首页',() => navigate({page:null}));
      else if (from || to) empty('未找到符合年份要求的文献','清除年份限制',resetYears);
      else empty('未找到文献，请尝试英文关键词或缩短检索词。','返回首页',() => location.assign('/'));
      return;
    }
    $('list').replaceChildren(...data.items.map(entry));
    pagination(data.page,Math.ceil(data.total/data.pageSize));
  } catch (e) {
    if (v !== version) return;
    empty(e.message,'重新检索',() => load());
    if (e.data?.code === 'UPSTREAM_UNAVAILABLE') {
      showSources(e.data,q);
      $('sources').append(button('仅查课程样本',()=>navigate({scope:'local',page:null})));
    }
  } finally { clearTimeout(waiting); }
}
function runSearch() {
  const q = $('q').value.trim();
  if (!q || [...q].length > 100) {
    $('hint').textContent = '请输入 1 至 100 个字符的检索词';
    $('hint').hidden = false;
    $('q').focus();
    return;
  }
  navigate({q,field:$('field').value,page:null,sort:null,scope:null});
}
$('search').onsubmit = e => {e.preventDefault();runSearch();};
$('q').oninput = () => $('hint').hidden = true;
$('field').onchange = () => {if ($('q').value.trim()) runSearch();};
$('topics').onclick = e => {
  if (e.target.tagName === 'BUTTON') {
    $('q').value = e.target.textContent;
    $('field').value = 'all';
    runSearch();
  }
};
$('sort').onchange = () => navigate({sort:$('sort').value,page:null});
function showYears(open) {
  $('range').hidden = !open;
  $('years').setAttribute('aria-expanded',open);
  $('yearError').textContent = '';
  if (open) {
    $('start').value = state().get('from') || '';
    $('end').value = state().get('to') || '';
    $('start').focus();
  }
}
$('years').onclick = () => showYears($('range').hidden);
document.addEventListener('click',e => {
  if (!$('range').contains(e.target) && !$('years').contains(e.target)) showYears(false);
});
document.addEventListener('keydown',e => {if (e.key==='Escape') showYears(false);});
$('range').onsubmit = e => {
  e.preventDefault();
  const from=$('start').value.trim(), to=$('end').value.trim();
  if ([from,to].some(x => x && !/^[1-9]\d{3}$/.test(x))) {
    $('yearError').textContent='年份须为四位正整数';
    return;
  }
  if (from && to && from>to) {
    $('yearError').textContent='起始年份不能晚于结束年份';
    return;
  }
  showYears(false);
  navigate({from,to,page:null});
};
function resetYears() {
  showYears(false);
  navigate({from:null,to:null,page:null});
}
$('reset').onclick = resetYears;
window.onpopstate = () => {dialog.close();showYears(false);load();};
$('notice').hidden = location.protocol === 'https:';
load();
