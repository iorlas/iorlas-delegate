import { useState } from 'react';
import { styles } from './styles';

const tailLimit = 1500,
  previewLimit = 600,
  previewLines = 12;
export function RecordedOutput({ output }: { output?: string }) {
  const [full, setFull] = useState(false);
  const [plain, setPlain] = useState(false);
  if (output === undefined || output === '')
    return <pre>{output === undefined ? 'No output was recorded.' : 'The command produced no output.'}</pre>;
  const tail = output.slice(-tailLimit);
  const preview = tail.slice(-previewLimit).split('\n').slice(-previewLines).join('\n');
  const bounded = preview !== tail;
  const text = full ? tail : preview;
  const diff = /^--- .+$/m.test(tail) && /^\+\+\+ .+$/m.test(tail) && /^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@/m.test(tail);
  return (
    <div className={`[&_pre]:m-0 [&_pre]:rounded-none ${full ? '[&_pre]:max-h-[560px]' : '[&_pre]:max-h-80'}`}>
      {diff && (
        <p className={`${styles.meta} px-4 py-1`}>
          Recorded diff tail · partial evidence
          {/* biome-ignore lint/a11y/useButtonType: This control is outside a form; retain the existing markup. */}
          <button className="ml-3" onClick={() => setPlain((value) => !value)}>
            {plain ? 'Diff view' : 'Plain text'}
          </button>
        </p>
      )}
      {diff && !plain ? (
        /* biome-ignore lint/a11y/useAriaPropsSupportedByRole: Preserve existing accessible markup. */
        <pre className="[&_code]:block [&_code]:whitespace-pre [&_span]:whitespace-pre" aria-label="Recorded diff tail">
          <code>
            {text.split('\n').map((line, i) => (
              <span
                // biome-ignore lint/suspicious/noArrayIndexKey: These existing positional keys preserve mounted row identity.
                key={i}
                className={line.startsWith('+') ? 'text-success' : line.startsWith('-') ? 'text-destructive' : ''}
              >
                {line}
                {'\n'}
              </span>
            ))}
          </code>
        </pre>
      ) : (
        <pre>{text}</pre>
      )}
      {bounded && (
        /* biome-ignore lint/a11y/useButtonType: This control is outside a form; retain the existing markup. */
        <button className="mx-4 my-2" aria-expanded={full} onClick={() => setFull((value) => !value)}>
          {full ? 'Show less tail' : 'Show full tail'}
        </button>
      )}
      {bounded && !full && (
        <p className={`${styles.meta} px-4 py-1`}>
          Preview · last {preview.length} of {tail.length} recorded characters
        </p>
      )}
      {output.length > tailLimit && (
        <p className="px-4 py-2 text-xs text-warning">Display limited to the last 1,500 recorded characters.</p>
      )}
    </div>
  );
}
