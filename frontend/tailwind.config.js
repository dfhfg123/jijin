/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        paper: '#F4F1EA',
        surface: '#FFFFFF',
        ink: '#14171A',
        'ink-2': '#3C4045',
        muted: '#7A7468',
        line: '#DED8CA',
        'line-strong': '#C3BCA9',
        accent: '#0B5B47',
        'accent-soft': '#DCE8E2',
        brick: '#B5502F',
        navy: '#1E3A5F',
        gold: '#A98A4B',
      },
      fontFamily: {
        sans: ['"PingFang SC"', '"Hiragino Sans GB"', '"Microsoft YaHei"', '"Source Han Sans SC"', 'sans-serif'],
        serif: ['"Songti SC"', '"Noto Serif SC"', '"Source Han Serif SC"', 'Georgia', 'serif'],
        mono: ['"SF Mono"', '"JetBrains Mono"', 'Menlo', 'Consolas', 'monospace'],
      },
      fontSize: {
        '2xs': ['10px', '14px'],
      },
    },
  },
  plugins: [],
}
