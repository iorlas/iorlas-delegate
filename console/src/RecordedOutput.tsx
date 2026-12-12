import { useState } from 'react';

const tailLimit = 1500, previewLimit = 600, previewLines = 12;
export function RecordedOutput({ output }: { output?: string }) {
  const [full, setFull] = useState(false);
  const [plain, setPlain] = useState(false);
  if (output === undefined || output === '') return <pre>
    {output === undefined ? 'No output was recorded.' : 'The command produced no output.'}</pre>;
  const tail = output.slice(-tailLimit);
  const preview = tail.slice(-previewLimit).split('\n').slice(-previewLines).join('\n');
  const bounded = preview !== tail;
  const text = full ? tail : preview;
  const diff = /^--- .+$/m.test(tail) && /^\+\+\+ .+$/m.test(tail) && /^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@/m.test(tail);
  return <div className={`recorded-output ${full ? 'output-full' : ''}`}>
    {diff && <p className="meta output-label">Recorded diff tail · partial evidence
      <button onClick={() => setPlain(value => !value)}>{plain ? 'Diff view' : 'Plain text'}</button>
    </p>}
    {diff && !plain ? <pre className="recorded-diff" aria-label="Recorded diff tail"><code>
      {text.split('\n').map((line, i) => <span key={i}
        className={line.startsWith('+') ? 'diff-added' : line.startsWith('-') ? 'diff-removed' : ''}>{line}{'\n'}</span>)}
    </code></pre> : <pre>{text}</pre>}
    {bounded && <button className="tail-toggle" aria-expanded={full} onClick={() => setFull(value => !value)}>
      {full ? 'Show less tail' : 'Show full tail'}
    </button>}
    {bounded && !full && <p className="meta output-label">Preview · last {preview.length} of {tail.length} recorded characters</p>}
    {output.length > tailLimit && <p className="cut-note">Display limited to the last 1,500 recorded characters.</p>}
  </div>;
}
