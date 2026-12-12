module.exports = {
  forbidden: [
    { name: 'no-circular', severity: 'error', from: {}, to: { circular: true } },
    { name: 'no-orphans', severity: 'error', from: { orphan: true, pathNot: ['\\.test\\.', 'test-setup'] }, to: {} },
    {
      name: 'ui-no-views',
      severity: 'error',
      from: { path: '^src/ui/' },
      to: { path: '^src/(App|Spend|SessionView|WatchView|Ledger|RecordedOutput)\\.' },
    },
    {
      name: 'models-no-ui',
      severity: 'error',
      from: { path: '^src/(types|model|api|storage|geometry|humanize|spendModel|watchSignals|polish)\\.ts$' },
      to: { path: '\\.tsx$' },
    },
  ],
  options: {
    parser: 'swc',
    doNotFollow: { path: 'node_modules' },
    tsConfig: { fileName: 'tsconfig.json' },
    exclude: { path: '\\.test\\.|test-setup' },
  },
};
