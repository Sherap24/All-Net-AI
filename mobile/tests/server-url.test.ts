import assert from 'node:assert/strict';
import { test } from 'node:test';
import { hostOf, normalizeServerUrl, resolveBuildOrigin, resolveMedia } from '../src/api/serverUrl.ts';

const release = (s: string) => {
  const r = normalizeServerUrl(s, { allowHttp: false });
  return r.ok ? r.origin : null;
};
const dev = (s: string) => {
  const r = normalizeServerUrl(s, { allowHttp: true });
  return r.ok ? r.origin : null;
};

test('a bare origin is accepted and tidied', () => {
  assert.equal(release('https://api.example.com'), 'https://api.example.com');
  assert.equal(release('  HTTPS://API.Example.com/ '), 'https://api.example.com');
  assert.equal(release('api.example.com'), 'https://api.example.com');
  assert.equal(release('https://api.example.com:443'), 'https://api.example.com');
  assert.equal(release('https://api.example.com:8443'), 'https://api.example.com:8443');
  assert.equal(release('https://[2001:DB8::1]:8443'), 'https://[2001:db8::1]:8443');
});

test('release builds refuse http, dev builds and web allow it', () => {
  assert.equal(release('http://192.168.1.20:8000'), null);
  assert.equal(dev('http://192.168.1.20:8000'), 'http://192.168.1.20:8000');
  assert.equal(dev('http://localhost:80'), 'http://localhost');
});

test('credentials, paths, queries, fragments and other schemes are refused', () => {
  for (const s of [
    '', ' ', 'https://', 'https:///x',
    'https://user:pass@api.example.com', 'https://good.com@evil.com', 'user@evil.com',
    'https://api.example.com/api/v1', 'https://api.example.com//', 'https://api.example.com?x=1', 'https://api.example.com/#a',
    'https://api.example.com\\@evil.com', 'https://api.exa mple.com', 'https://api.example.com\n.evil.com',
    'ftp://api.example.com', 'javascript:alert(1)', 'file:///etc/passwd',
    'https://api.example.com:0', 'https://api.example.com:70000', 'https://api.example.com:', 'https://api..example.com',
    'https://-bad.com', 'https://999.1.1.1', 'https://12345', 'https://[nope]',
  ]) {
    assert.equal(release(s), null, JSON.stringify(s));
  }
});

test('build address: web keeps its same-origin and localhost rules', () => {
  const web = (v?: string) => resolveBuildOrigin(v, { web: true, dev: false });
  assert.equal(web('same-origin'), '');
  assert.equal(web(''), '');
  assert.equal(web(undefined), 'http://localhost:8000');
  assert.equal(web('http://localhost:8100/'), 'http://localhost:8100');
});

test('build address: a native release without a usable https address has no server', () => {
  const native = (v: string | undefined, isDev = false) => resolveBuildOrigin(v, { web: false, dev: isDev });
  assert.equal(native(undefined), null);
  assert.equal(native(''), null);
  assert.equal(native('same-origin'), null);
  assert.equal(native('http://192.168.1.20:8000'), null);
  assert.equal(native('https://api.example.com/'), 'https://api.example.com');
  assert.equal(native(undefined, true), 'http://localhost:8000');
  assert.equal(native('http://192.168.1.20:8000', true), 'http://192.168.1.20:8000');
});

test('media stays on the current server', () => {
  const o = 'https://api.example.com';
  const m = '/api/v1/media/s1/shots/1.jpg?t=abc';
  assert.equal(resolveMedia(m, o), o + m);
  assert.equal(resolveMedia(o + m, o), o + m);
  assert.equal(resolveMedia('https://API.example.com:443' + m, o), 'https://API.example.com:443' + m);
  assert.equal(resolveMedia('media/s1/a.jpg', o), `${o}/api/v1/media/s1/a.jpg`);
  assert.equal(resolveMedia(m, null), null);
  assert.equal(resolveMedia(null, o), null);
  // Behind a proxy the server may think it is http or on an internal host.
  assert.equal(resolveMedia('http://api.example.com' + m, o), o + m);
  assert.equal(resolveMedia('http://10.0.0.5:8000' + m, o), o + m);
});

test('media from anywhere else is refused', () => {
  const o = 'https://api.example.com';
  for (const u of [
    'https://evil.com/x.jpg', 'https://api.example.com.evil.com/x.jpg', 'https://api.example.com@evil.com/x.jpg',
    '//evil.com/x.jpg', '/\\evil.com/x.jpg', '/\t/evil.com/x.jpg', 'https://evil.com/?/api/v1/media/x',
    'data:image/png;base64,AAAA', 'file:///data/x', 'blob:https://evil.com/1', 'content://media/1', 'javascript:alert(1)',
  ]) {
    assert.equal(resolveMedia(u, o), null, u);
  }
});

test('same-origin web media resolves against the page', () => {
  const page = 'https://app.example.com';
  assert.equal(resolveMedia('/api/v1/media/a.jpg', '', page), '/api/v1/media/a.jpg');
  assert.equal(resolveMedia(`${page}/api/v1/media/a.jpg`, '', page), `${page}/api/v1/media/a.jpg`);
  assert.equal(resolveMedia('https://evil.com/a.jpg', '', page), null);
});

test('hostOf drops the scheme only', () => {
  assert.equal(hostOf('https://a.example.com:8443'), 'a.example.com:8443');
});

test('"none" is a build without a server, on the web too', () => {
  for (const web of [true, false]) for (const dev of [true, false]) assert.equal(resolveBuildOrigin(' None ', { web, dev }), null);
});
