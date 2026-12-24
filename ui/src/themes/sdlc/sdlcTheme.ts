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
    '--text-display-1-size': 'clamp(2.5rem, 1.5rem + 2.5vw, 3.25rem)',
    '--text-display-1-leading': '1.08',
    '--text-display-3-size': 'clamp(2rem, 1.25rem + 2vw, 3.25rem)',
    '--text-display-3-leading': '1.12',
  },
  components: {
    // Large buttons are the landing page's calls to action: give them a full touch target.
    button: {
      'size:lg': { minHeight: '44px', paddingInline: '20px' },
    },
  },
});
