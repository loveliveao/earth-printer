import { useEffect, useRef } from 'react';
import { Terminal } from 'lucide-react';

const EMPTY_LOGS: string[] = [];

interface Props {
  logs?: string[];
  compact?: boolean;
}

export default function ExecutionLogs({ logs = EMPTY_LOGS, compact = false }: Props) {
  const linesRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const element = linesRef.current;
    if (element) element.scrollTop = element.scrollHeight;
  }, [logs]);

  return (
    <section className={`execution-logs ${compact ? 'compact' : ''}`} aria-label="实时执行日志">
      <div className="execution-log-heading"><span><Terminal size={13} />实时执行日志</span><small>{logs.length} 条</small></div>
      <div ref={linesRef} className="execution-log-lines" role="log" aria-live="polite" aria-relevant="additions">
        {logs.length ? logs.map((line, index) => (
          <div className="execution-log-line" key={`${index}-${line}`}><span>{String(index + 1).padStart(2, '0')}</span><code>{line}</code></div>
        )) : <div className="execution-log-empty">等待后端执行日志…</div>}
      </div>
    </section>
  );
}
