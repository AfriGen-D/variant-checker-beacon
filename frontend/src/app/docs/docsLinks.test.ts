import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from '@jest/globals';

// The deployed Beacon serves beacon_api/urls_boolean.py. A link on /docs that
// it does not route is a 404 for the visitor.
const page = readFileSync(join(__dirname, 'page.tsx'), 'utf8');
const urls = readFileSync(
  join(__dirname, '../../../../beacon_api/urls_boolean.py'),
  'utf8',
);

const routes = new Set([...urls.matchAll(/path\('([^'<]*)'/g)].map(m => `/api/${m[1]}`));
const linked = [...page.matchAll(/['"](\/api\/[^'"?]*)/g)].map(m => m[1]);

describe('API docs page', () => {
  it('links to some endpoints', () => {
    expect(linked.length).toBeGreaterThan(0);
  });

  it('only links to routes the public Beacon serves', () => {
    expect(linked.filter(path => !routes.has(path))).toEqual([]);
  });
});
