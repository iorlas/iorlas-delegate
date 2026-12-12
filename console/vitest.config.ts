import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';
export default defineConfig({
  resolve: { tsconfigPaths: true },
  plugins: [react()],
  test: {
    css: { include: [/style\.css/] },
    environment: 'jsdom',
    setupFiles: ['./src/test-setup.ts'],
    restoreMocks: true,
    coverage: {
      provider: 'v8',
      include: ['src/**/*.{ts,tsx}'],
      exclude: ['src/**/*.test.{ts,tsx}', 'src/test-setup.ts'],
      reporter: ['text', 'json-summary'],
      thresholds: { lines: 96.51, branches: 87.75, functions: 96.25, statements: 94.69 },
    },
  },
});
