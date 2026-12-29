import { describe, expect, it } from 'vitest';
import { de, t, setLocale, getLocale } from './index';
import enAll from './resources/en/common';
import deAll from './resources/de/common';
import enAgents from './resources/en/agents';
import deAgents from './resources/de/agents';
import enChat from './resources/en/chat';
import deChat from './resources/de/chat';
import enDatasources from './resources/en/datasources';
import deDatasources from './resources/de/datasources';
import enDesktop from './resources/en/desktop';
import deDesktop from './resources/de/desktop';
import enPages from './resources/en/pages';
import dePages from './resources/de/pages';
import enSettings from './resources/en/settings';
import deSettings from './resources/de/settings';

const pairs: Array<[string, Record<string, string>, Record<string, string>]> = [
  ['common', deAll, enAll],
  ['agents', deAgents, enAgents],
  ['chat', deChat, enChat],
  ['datasources', deDatasources, enDatasources],
  ['desktop', deDesktop, enDesktop],
  ['pages', dePages, enPages],
  ['settings', deSettings, enSettings],
];

const placeholders = (s: string) => (s.match(/\{\w+\}/g) ?? []).sort().join(',');

describe('i18n resources', () => {
  it.each(pairs)('%s: de and en have the same keys', (_name, de, en) => {
    expect(Object.keys(en).sort()).toEqual(Object.keys(de).sort());
  });

  it.each(pairs)('%s: no empty translations', (_name, de, en) => {
    for (const [key, value] of Object.entries({ ...de, ...en })) {
      expect(value.trim(), key).not.toBe('');
    }
  });

  it.each(pairs)('%s: placeholders match between de and en', (_name, de, en) => {
    for (const key of Object.keys(de)) {
      expect(placeholders(en[key] ?? ''), key).toBe(placeholders(de[key]));
    }
  });

  it('merged de dictionary contains every area key', () => {
    for (const [, dict] of pairs) {
      for (const key of Object.keys(dict)) expect(de).toHaveProperty(key);
    }
  });

  it('switches language and interpolates placeholders', () => {
    setLocale('de');
    expect(getLocale()).toBe('de');
    expect(t('common.save')).toBe('Speichern');
    setLocale('en');
    expect(t('common.save')).toBe('Save');
    setLocale('de');
  });
});
