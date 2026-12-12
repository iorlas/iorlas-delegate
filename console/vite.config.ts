import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig({
  resolve: { tsconfigPaths: true },
  base: '/',
  plugins: [react(), tailwindcss()],
  build: { assetsInlineLimit: 0, outDir: 'dist', assetsDir: 'assets' },
});
