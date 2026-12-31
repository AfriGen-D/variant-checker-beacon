import { describe, expect, it } from '@jest/globals';
import { metadata as about } from './about/layout';
import { generateMetadata } from './datasets/[id]/layout';
import { metadata as datasets } from './datasets/layout';
import { metadata as docs } from './docs/layout';

const titleFor = async (id: string) =>
  (await generateMetadata({ params: Promise.resolve({ id }) })).title;

describe('page titles', () => {
  it('names each section; the root layout adds the site name', () => {
    expect(about.title).toBe('About');
    expect(docs.title).toBe('API documentation');
    expect(datasets.title).toEqual({ default: 'Datasets', template: '%s — Beacon' });
  });

  it('names the dataset in its title', async () => {
    expect(await titleFor('H3A_V6_AFR')).toBe('Dataset H3A_V6_AFR');
    expect(await titleFor('a%20b')).toBe('Dataset a b');
  });

  it('keeps an undecodable id as written instead of throwing', async () => {
    expect(await titleFor('100%')).toBe('Dataset 100%');
  });
});
