import { defineTheme } from '@astryxdesign/core/theme';
import { neutralTheme } from '@astryxdesign/theme-neutral';

/**
 * The same family as varun-singh-portfolio's midnight theme: navy surfaces, a violet accent,
 * Unbounded, Onest and Geist Mono. What is new here is one colour per role. Planner is blue,
 * coder purple, tester orange, reviewer pink, and the person green; the categorical data
 * tokens carry them, and app.css maps them to `data-agent`. Each colour is [light, dark].
 */
export const sdlcTheme = defineTheme({
  name: 'sdlc',
  extends: neutralTheme,
  typography: {
    body: { family: 'Onest', fallbacks: 'ui-sans-serif, system-ui, sans-serif' },
    heading: { family: 'Unbounded', fallbacks: 'ui-sans-serif, system-ui, sans-serif' },
  },
  tokens: {
    '--font-family-code': "'Geist Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",

    '--color-data-categorical-blue': ['#0369A8', '#4CC2FF'],
    '--color-data-categorical-purple': ['#6D28D9', '#A78BFA'],
    '--color-data-categorical-orange': ['#A84E00', '#FFB13B'],
    '--color-data-categorical-pink': ['#BE1B73', '#FF7AB8'],
    '--color-data-categorical-green': ['#047452', '#3DE0A2'],

    '--color-background-body': ['#F5F7FA', '#0B1220'],
    '--color-background-surface': ['#FFFFFF', '#111A2E'],
    '--color-background-card': ['#FFFFFF', '#0F1729'],
    '--color-background-popover': ['#FFFFFF', '#111A2E'],
    '--color-background-muted': ['#EEF2F7', '#0E1626'],
    '--color-syntax-background': ['#FFFFFF', '#0D1526'],

    '--color-accent': ['#6D28D9', '#A78BFA'],
    '--color-accent-muted': ['#6D28D914', '#A78BFA24'],
    '--color-on-accent': ['#FFFFFF', '#1A0B3D'],
    '--color-text-accent': ['#6D28D9', '#C4B5FD'],
    '--color-icon-accent': ['#6D28D9', '#C4B5FD'],

    '--color-text-primary': ['#0B1220', '#E6EDF7'],
    '--color-text-secondary': ['#4A5A70', '#9DB0CA'],
    '--color-icon-primary': ['#0B1220', '#E6EDF7'],
    '--color-icon-secondary': ['#4A5A70', '#9DB0CA'],

    '--color-border': ['#0B122017', '#8FA3BF29'],
    '--color-border-emphasized': ['#C9D3E0', '#2A3A57'],
    '--color-border-control': ['#C9D3E0', '#2A3A57'],

    '--text-display-1-size': 'clamp(2.5rem, 1.5rem + 3.4vw, 4.25rem)',
    '--text-display-1-leading': '1.04',
    '--text-display-1-weight': '700',
    '--text-display-3-size': 'clamp(1.5rem, 1.05rem + 1.4vw, 2.375rem)',
    '--text-display-3-leading': '1.15',
    '--text-display-3-weight': '700',
  },
  components: {
    // Large buttons are the landing page's calls to action: give them a full touch target.
    button: {
      'size:lg': { minHeight: '44px', paddingInline: '20px' },
    },
    // The product name outranks the nav links beside it.
    'top-nav-heading': {
      base: { fontSize: '16px', fontWeight: '700' },
    },
  },
});
