import React, { useCallback, useEffect, useState } from 'react';
import { endSession, readSession } from '../api';

const average = (values) => Math.round(values.reduce((sum, value) => sum + value, 0) / values.length);

function Stat({ label, value }) {
  return (
    <div className="bg-white p-4 rounded-xl shadow-sm border border-gray-200">
      <h3 className="text-sm font-medium text-gray-500">{label}</h3>
      <p className="text-2xl font-semibold text-gray-900">{value}</p>
    </div>
  );
}

export default function SessionPanel({ onDeleted }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');

  const load = useCallback(() => {
    setError('');
    return readSession().then(setData).catch((problem) => setError(problem.message));
  }, []);
  useEffect(() => { load(); }, [load]);

  const remove = async () => {
    try {
      await endSession();
      onDeleted();
      setData({ notes: {}, traces: [] });
      setError('');
    } catch (problem) {
      setError(problem.message);
    }
  };

  if (!data) {
    return error
      ? <p className="text-sm text-red-700">{error} <button onClick={load} className="underline">Try again</button></p>
      : <p className="text-sm text-gray-500">Loading…</p>;
  }

  const { notes, traces } = data;
  return (
    <div className="space-y-6">
      {error && <p className="text-sm text-red-700">{error}</p>}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <Stat label="Questions" value={traces.length} />
        <Stat label="Average time" value={traces.length ? `${average(traces.map((t) => t.ms))} ms` : '–'} />
        <Stat label="Model calls" value={traces.reduce((sum, t) => sum + t.model_calls, 0)} />
        <Stat label="Tokens" value={traces.reduce((sum, t) => sum + t.tokens, 0).toLocaleString()} />
      </div>

      <section className="bg-white p-6 rounded-xl shadow-sm border border-gray-200">
        <h2 className="text-lg font-medium text-gray-900 mb-3">Last 50 questions</h2>
        {traces.length === 0 ? (
          <p className="text-sm text-gray-500">Nothing yet. Ask something in the chat.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="text-gray-500">
                <tr>{['Time', 'Result', 'Took', 'Model calls', 'Tools used'].map((h) => <th key={h} className="py-1 pr-4 font-medium">{h}</th>)}</tr>
              </thead>
              <tbody className="text-gray-800">
                {traces.map((trace) => (
                  <tr key={trace.at} className="border-t border-gray-100">
                    <td className="py-1.5 pr-4">{new Date(trace.at * 1000).toLocaleTimeString()}</td>
                    <td className="py-1.5 pr-4">{trace.kind.replace('_', ' ')}</td>
                    <td className="py-1.5 pr-4">{trace.ms} ms</td>
                    <td className="py-1.5 pr-4">{trace.model_calls}</td>
                    <td className="py-1.5 pr-4">{trace.tools.join(', ') || 'none'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="bg-white p-6 rounded-xl shadow-sm border border-gray-200">
        <h2 className="text-lg font-medium text-gray-900 mb-3">Notes you asked me to remember</h2>
        {Object.keys(notes).length === 0 ? (
          <p className="text-sm text-gray-500">None. Try “Remember that I'm hiring for a frontend role”.</p>
        ) : (
          <dl className="text-sm space-y-1">
            {Object.entries(notes).map(([key, value]) => (
              <div key={key} className="flex gap-2"><dt className="font-medium">{key}:</dt><dd className="break-words min-w-0">{value}</dd></div>
            ))}
          </dl>
        )}
      </section>

      <section className="text-sm text-gray-600">
        <p>When AI answers are on, your messages are sent to Groq or OpenAI to write the reply. Only this browser tab can open this session, and it stops working after two hours without use.</p>
        <button onClick={remove} className="mt-3 px-4 py-2 border border-red-300 text-red-700 rounded-lg hover:bg-red-50 font-medium">
          Delete my session
        </button>
      </section>
    </div>
  );
}
