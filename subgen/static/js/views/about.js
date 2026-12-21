// About SubGen (opened from the end of the Settings menu): brand panel, Support, Project and Legal, copyright line.
// /about/license and /about/third-party show the license texts this server ships, so they work offline.
import { api, request } from '../api.js';
import { html, render, $, delegate } from '../ui/dom.js';
import { icon } from '../ui/icons.js';
import { notify } from '../ui/toast.js';
import { errorState, skeletonRows } from '../ui/components.js';

const REPO = 'https://github.com/Fahed-Alhammadi/SubGen';
const SITE = 'https://fahed-alhammadi.github.io/SubGen/';
const LINKS = {
  help: `${REPO}#readme`,
  feedback: `${REPO}/issues`,
  website: SITE,
  source: REPO,
  privacy: `${SITE}privacy.html`,
};

export async function mount(ctx) {
  const pageName = ctx.params.page || '';
  if (pageName === 'license') return mountLicense(ctx);
  if (pageName === 'third-party') return mountThirdParty(ctx);
  return mountAbout(ctx);
}

/* ---------------- About ---------------- */

/** Copy to the clipboard. The Clipboard API only exists on HTTPS and localhost; SubGen also runs on plain HTTP. */
async function copyText(text) {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // fall through to the older way
  }
  const area = document.createElement('textarea');
  area.value = text;
  area.setAttribute('readonly', '');
  area.className = 'sr-only';
  document.body.append(area);
  area.select();
  let ok = false;
  try {
    ok = document.execCommand('copy');
  } catch {
    ok = false;
  }
  area.remove();
  return ok;
}

/** ↗ opens a page in a new tab, › a page of SubGen. */
function row(iconName, title, { href, detail = '', inside = false }) {
  const attrs = inside ? '' : html` target="_blank" rel="noopener"`;
  return html`<a class="about-row" href="${href}"${attrs}>
    ${icon(iconName, { cls: 'about-row-icon' })}
    <span class="about-row-title">${title}${inside ? '' : html`<span class="sr-only"> (opens in a new tab)</span>`}</span>
    ${detail ? html`<span class="about-row-detail">${detail}</span>` : ''}
    ${icon(inside ? 'chevron-right' : 'external', { cls: 'about-row-end' })}
  </a>`;
}

function group(id, title, rows) {
  return html`<section class="about-group" aria-labelledby="about-${id}">
    <h2 id="about-${id}">${title}</h2>
    <div class="about-card">${rows}</div>
  </section>`;
}

async function mountAbout(ctx) {
  ctx.setTitle('About SubGen');
  const root = ctx.root;
  let version = '';
  try {
    ({ version = '' } = await api.get('/api/session'));
  } catch (err) {
    if (err.status === 401) return undefined;
  }
  if (!ctx.isCurrent()) return undefined;

  const label = version ? `Version ${version}` : '';
  render(
    root,
    html`<div class="about">
      <a class="crumb about-back" href="/settings">${icon('chevron-left')}Settings</a>
      <h1 class="sr-only">About SubGen</h1>
      <section class="about-panel" aria-label="SubGen">
        <span class="about-motif" aria-hidden="true"></span>
        <img class="about-tile" src="/static/favicon.svg" alt="" width="56" height="56">
        <p class="about-name">SubGen</p>
        ${label ? html`<button type="button" class="about-version" data-action="copy-version" aria-label="${label}, copy">${label}</button>` : ''}
        <p class="about-by">Developed by Fahed Alhammadi</p>
      </section>
      ${group('support', 'Support', html`
        ${row('help', 'Help and documentation', { href: LINKS.help })}
        ${row('message', 'Send feedback', { href: LINKS.feedback })}`)}
      ${group('project', 'Project', html`
        ${row('globe', 'Official website', { href: LINKS.website })}
        ${row('code', 'Source code', { href: LINKS.source })}
        ${version ? row('news', 'What’s new', { href: `${REPO}/releases/tag/v${encodeURIComponent(version)}` }) : ''}`)}
      ${group('legal', 'Legal', html`
        ${row('shield', 'Privacy policy', { href: LINKS.privacy })}
        ${row('file', 'Software license', { href: '/about/license', detail: 'MIT', inside: true })}
        ${row('book', 'Third-party licenses', { href: '/about/third-party', inside: true })}`)}
      <p class="about-foot">© ${new Date().getFullYear()} Fahed Alhammadi</p>
    </div>`,
  );

  let timer = 0;
  const stop = delegate(root, 'click', {
    'copy-version': async (button) => {
      if (!(await copyText(version))) {
        notify.error('Could not copy the version. Select it and copy it by hand.');
        return;
      }
      button.textContent = 'Copied';
      notify.ok(`Copied ${label}`);
      clearTimeout(timer);
      timer = setTimeout(() => { button.textContent = label; }, 1500);
    },
  });
  return () => {
    clearTimeout(timer);
    stop();
  };
}

/* ---------------- License texts ---------------- */

function legalPage(title, intro, body) {
  return html`<div class="about about-legal">
    <a class="crumb about-back" href="/about">${icon('chevron-left')}About SubGen</a>
    <h1 class="about-title">${title}</h1>
    ${intro ? html`<p class="muted">${intro}</p>` : ''}
    ${body}
  </div>`;
}

async function mountLicense(ctx) {
  ctx.setTitle('Software license');
  render(ctx.root, legalPage('Software license', 'SubGen is open source under the MIT License.', skeletonRows(6)));
  let text;
  try {
    const res = await fetch('/static/legal/LICENSE.txt', { credentials: 'same-origin' });
    if (!res.ok) throw new Error('The license text could not be loaded. Reload the page to try again.');
    // The file is wrapped at 80 characters: join each paragraph so it wraps to the screen instead.
    text = (await res.text()).replace(/([^\n])\n(?=[^\n])/g, '$1 ');
  } catch (err) {
    if (!ctx.isCurrent()) return undefined;
    render(ctx.root, legalPage('Software license', '', errorState(err)));
    $('[data-action=retry-load]', ctx.root)?.addEventListener('click', () => ctx.reload());
    return undefined;
  }
  if (!ctx.isCurrent()) return undefined;
  render(ctx.root, legalPage('Software license', 'SubGen is open source under the MIT License.', html`<pre class="about-text" tabindex="0">${text}</pre>`));
  return undefined;
}

async function mountThirdParty(ctx) {
  ctx.setTitle('Third-party licenses');
  const intro = 'SubGen ships the fonts and Python packages below. Open one to read its license and notices.';
  render(ctx.root, legalPage('Third-party licenses', intro, skeletonRows(8)));
  let data;
  try {
    data = await api.get('/api/licenses');
  } catch (err) {
    if (err.status === 401 || !ctx.isCurrent()) return undefined;
    render(ctx.root, legalPage('Third-party licenses', '', errorState(err)));
    $('[data-action=retry-load]', ctx.root)?.addEventListener('click', () => ctx.reload());
    return undefined;
  }
  if (!ctx.isCurrent()) return undefined;

  const item = (kind, key, name, version, license) => html`<details class="about-license" data-kind="${kind}" data-key="${key}">
    <summary>
      <span class="about-license-name">${name}${version ? html` <span class="muted">${version}</span>` : ''}</span>
      <span class="about-row-detail">${license}</span>
    </summary>
    <pre class="about-text" tabindex="0" data-text>Loading…</pre>
  </details>`;
  render(
    ctx.root,
    legalPage('Third-party licenses', intro, html`
      ${group('fonts', 'Fonts', data.fonts.map((f) => item('font', f.url, f.name, '', f.license)))}
      ${group('packages', `Python packages (${data.packages.length})`, data.packages.map((p) => item('package', p.id, p.name, p.version, p.license)))}
      <p class="small muted">The image also contains system packages from Ubuntu, such as Python and ffmpeg. Their notices are in <code>/usr/share/doc</code> inside the container.</p>`),
  );

  // Load a text only when its entry is opened: all of them together are several megabytes.
  const onToggle = async (event) => {
    const details = event.target;
    if (!(details instanceof HTMLDetailsElement) || !details.open || details.dataset.loaded) return;
    details.dataset.loaded = '1';
    const out = $('[data-text]', details);
    const url = details.dataset.kind === 'font' ? details.dataset.key : `/api/licenses/${encodeURIComponent(details.dataset.key)}`;
    try {
      const res = details.dataset.kind === 'font'
        ? await fetch(url, { credentials: 'same-origin' })
        : await request('GET', url, { raw: true });
      if (!res.ok) throw new Error('Could not load this license.');
      out.textContent = await res.text();
    } catch (err) {
      delete details.dataset.loaded;
      out.textContent = err.message || 'Could not load this license.';
    }
  };
  ctx.root.addEventListener('toggle', onToggle, true);
  return () => ctx.root.removeEventListener('toggle', onToggle, true);
}
