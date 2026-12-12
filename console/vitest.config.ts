import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
export default defineConfig({
  plugins: [react()],
  test: {
    css: { include: [/style\.css/] }, environment: 'jsdom',
    setupFiles: ['./src/test-setup.ts'], restoreMocks: true,
  },
});
