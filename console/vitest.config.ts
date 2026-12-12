import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
export default defineConfig({
  resolve: { tsconfigPaths: true },
  plugins: [react()],
  test: {
    css: { include: [/style\.css/] }, environment: 'jsdom',
    coverage: {
      provider: 'v8', include: ['src/**/*.{ts,tsx}'],
      exclude: ['src/**/*.test.{ts,tsx}', 'src/test-setup.ts'], reporter: ['text', 'json-summary'],
      thresholds: { lines: 96.51, branches: 87.75, functions: 96.25, statements: 94.69 },
    },
    setupFiles: ['./src/test-setup.ts'], restoreMocks: true,
  },
});
