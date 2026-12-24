import { defineTheme } from '@astryxdesign/core/theme';
import { neutralTheme } from '@astryxdesign/theme-neutral';

/**
 * Neutral graphite with JetBrains Mono for code. Every agent action is shown as an MCP
 * call in the code face, so it is the one place the theme departs from Neutral.
 * Status (running, passed, failed) uses the system's warning, success and error colors.
 */
export const sdlcTheme = defineTheme({
  name: 'sdlc',
  extends: neutralTheme,
  tokens: {
    '--font-family-code':
      "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
    // Display sizes for the landing page: the hero head and the section heads under it.
    '--text-display-1-size': 'clamp(2.25rem, 1.5rem + 2vw, 3rem)',
    '--text-display-1-leading': '1.08',
    '--text-display-3-size': 'clamp(1.5rem, 1.2rem + 0.8vw, 2rem)',
    '--text-display-3-leading': '1.15',
    '--text-display-3-weight': '600',
    '--text-display-1-weight': '600',
  },
  components: {
    // Large buttons are the landing page's calls to action: give them a full touch target.
    button: {
      'size:lg': { minHeight: '44px', paddingInline: '20px' },
    },
    // The product name outranks the nav links beside it.
    'top-nav-heading': {
      base: { fontSize: '16px', fontWeight: '600' },
    },
  },
});
