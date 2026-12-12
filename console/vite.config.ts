import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  resolve: { tsconfigPaths: true },
  base: '/',
  plugins: [react(), tailwindcss()],
  build: { assetsInlineLimit: 0, outDir: 'dist', assetsDir: 'assets' },
});
