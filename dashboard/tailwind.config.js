/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      colors: {
        cc: {
          bg: '#040D12',
          card: 'rgba(10, 30, 36, 0.6)',
          teal: '#2DD4BF',
          cyan: '#22D3EE',
          amber: '#F5B748',
          red: '#F87171',
          green: '#34D399',
          text: '#E6FFFA',
          muted: '#7FA8A8',
        },
      },
    },
  },
  plugins: [],
}
