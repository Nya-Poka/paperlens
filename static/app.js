'use strict';
const $ = id => document.getElementById(id);
const icons = {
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
async function get(url) {
  const ctrl = new AbortController();
  const cancel = setTimeout(() => ctrl.abort(),5000);
  try {
    const response = await fetch(url,{signal:ctrl.signal});
    const data = await response.json();
    if (!response.ok) throw new Error(data.message || '服务器暂时不可用');
    return data;
  } catch (e) {
    if (ctrl.signal.aborted) throw new Error('请求超过 5 秒，请重试');
    if (e instanceof TypeError || e instanceof SyntaxError) throw new Error('无法连接检索服务，请检查网络');
    throw e;
  } finally { clearTimeout(cancel); }
}
function metadata(item) {
  const row = node('div',undefined,'meta');
  row.append(node('span', item.year || '年份未知','year'),
    node('span', item.authors.join(', ') || '作者未知'),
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
    else load();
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
  title.append(button(item.title,() => detail(item.id)));
  info.append(title,metadata(item),node('p',item.abstract || '暂无摘要','blurb'));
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
async function detail(id) {
  const ver = ++dialogVersion;
  modal('正在读取文献…');
  try {
    const item = await get('/api/papers/'+id);
    if (!dialog.open || ver !== dialogVersion) return;
    modal(item.title);
    const actions = node('div',undefined,'actions');
    if (item.url && /^https:\/\//i.test(item.url)) {
      const link = node('a','访问原文','primary');
      link.href = item.url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.append(icon('external',16));
      actions.append(link);
    }
    actions.append(button('返回列表',() => dialog.close(),'outline'));
    $('body').append(metadata(item),node('h3','摘要与导读'),node('p',item.abstract || '暂无摘要'),
      node('h3','文献来源'),node('p',[item.source,item.sourceId,item.doi && 'DOI '+item.doi].filter(Boolean).join('  /  ')),actions);
  } catch (e) {
    if (dialog.open && ver === dialogVersion) {
      modal(e.message);
      $('body').append(button('重试',() => detail(id),'outline'));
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
    ['组合关键词','用空格分隔多个词，例如“TCP 拥塞”。每个词都要命中，英文不区分大小写。默认查题名、作者和摘要，也可以指定字段。'],
    ['筛选与排序','年份区间包含首尾两年，可只填一端。相关度按题名、作者、摘要分别计 3、2、1 分，每个词只取最高分。'],
    ['查看与收藏','点击题名查看详情及可用的原文链接。书签图标将文献快照保存到当前浏览器，清除浏览器数据会移除收藏。'],
    ['检索范围','只检索服务器已收录的文献。初始文献库包含网络论文与 RFC 协议文档，配有项目编写的中文导读。引用请以原始出版物为准。']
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
async function load(scroll = false) {
  const v = ++version;
  const p = state();
  const fav = p.has('saved');
  const q = p.get('q') || '';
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
  $('start').value = from || '';
  $('end').value = to || '';
  $('years').querySelector('span').textContent = from || to ? (from || '不限')+' – '+(to || '不限') : '全部年份';
  $('heading').textContent = fav ? '我的收藏' : q ? '检索结果' : '全部文献';
  $('total').textContent = '';
  $('pages').replaceChildren();
  $('hint').hidden = true;
  if (scroll) $('results').scrollIntoView();
  const waiting = setTimeout(() => { if (v === version) empty('正在检索…'); },180);
  try {
    let data;
    if (fav) {
      const items = [...saved.values()].reverse();
      const page = Math.min(Math.max(1,Number(p.get('page')) || 1),Math.ceil(items.length/10) || 1);
      data = {items:items.slice((page-1)*10,page*10),total:items.length,page,pageSize:10};
    } else {
      data = await get((q ? '/api/papers?' : '/api/library?')+p);
    }
    if (v !== version) return;
    $('total').textContent = '共 '+data.total+' 篇';
    if (!data.items.length) {
      if (fav) empty('暂无收藏，点击文献右侧的书签即可收藏。','浏览文献',() => location.assign('/'));
      else if (data.total) empty('该页没有文献','回到首页',() => navigate({page:null}));
      else if (from || to) empty('未找到符合年份要求的文献','清除年份限制',resetYears);
      else empty('未找到文献，请尝试其他检索词。','浏览全部文献',() => location.assign('/'));
      return;
    }
    $('list').replaceChildren(...data.items.map(entry));
    pagination(data.page,Math.ceil(data.total/data.pageSize));
  } catch (e) {
    if (v === version) empty(e.message,'重新加载',() => load());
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
  navigate({q,field:$('field').value,page:null,sort:null});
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
get('/api/stats').then(data => {
  $('stats').textContent = '已收录 '+data.count+' 篇文献'+(data.updatedAt ? '　更新于 '+new Date(data.updatedAt).toLocaleString('zh-CN') : '');
}).catch(() => { $('stats').textContent = '暂时无法获取文献库统计'; });
load();
