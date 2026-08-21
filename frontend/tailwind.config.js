/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        military: {
          50:  '#f2f5ed',
          100: '#e0e8d4',
          200: '#c2d4ac',
          300: '#9ebc7c',
          400: '#7eb85a',
          500: '#5a9a3e',
          600: '#3d7a2e',
          700: '#2e5f22',
          800: '#1f4218',
          900: '#111a13',
          950: '#0a100c',
        },
        ivory: {
          50:  '#fefcf8',
          100: '#fdf7ed',
          200: '#faf0db',
          300: '#f2e3be',
          400: '#e8d4a0',
          500: '#dcc084',
          600: '#c8a86a',
          700: '#a88850',
          800: '#7e6a42',
          900: '#5c4f36',
        },
      },
      boxShadow: {
        'neuro-dark-sm':  '3px 3px 7px rgba(0,0,0,0.55), -3px -3px 7px rgba(255,255,255,0.06)',
        'neuro-light-sm': '3px 3px 7px rgba(0,0,0,0.18), -3px -3px 7px rgba(255,255,255,0.80)',
        'neuro-dark-md':  '7px 7px 16px rgba(0,0,0,0.65), -7px -7px 16px rgba(255,255,255,0.07)',
        'neuro-light-md': '7px 7px 16px rgba(0,0,0,0.18), -7px -7px 16px rgba(255,255,255,0.80)',
        'neuro-dark-inset':  'inset 3px 3px 7px rgba(0,0,0,0.55), inset -3px -3px 7px rgba(255,255,255,0.06)',
        'neuro-light-inset': 'inset 3px 3px 7px rgba(0,0,0,0.12), inset -3px -3px 7px rgba(255,255,255,0.72)',
      },
    },
  },
  plugins: [],
}
