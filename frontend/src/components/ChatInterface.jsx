import React, { useEffect, useRef, useState } from 'react';
import { sendMessage } from '../api';

export const GREETING = {
  role: 'assistant',
  kind: 'chat',
  content:
    "Ask me about Muhammad Shiraz's published projects and research. I search his public case studies, show the passages I used, and say so when the answer isn't there.",
};

const EXAMPLES = [
  'Which CMS runs the yacht booking site?',
  'Which driver safety violations does Pasban track?',
  'How many yachts were booked last month?',
];

const LABELS = {
  not_found: { text: 'Not in the documents', style: 'bg-amber-100 text-amber-800' },
  search: { text: 'Search results, not an AI answer', style: 'bg-blue-100 text-blue-800' },
  error: { text: 'Error', style: 'bg-red-100 text-red-800' },
};

function Sources({ sources, title, openFirst }) {
  return (
    <div className="mt-3 space-y-1.5">
      <p className="text-xs font-medium text-gray-500">{title}</p>
      {sources.map((source, index) => (
        <details key={source.id} open={openFirst && index === 0} className="text-xs border border-gray-200 rounded bg-gray-50">
          <summary className="px-2 py-1.5 cursor-pointer text-gray-700">
            {source.title}: {source.heading}
          </summary>
          <div className="px-2 pb-2 text-gray-600">
            <p className="whitespace-pre-wrap break-words max-h-48 overflow-y-auto">{source.text}</p>
            <a href={source.url} target="_blank" rel="noreferrer" className="text-blue-600 underline">
              Open on GitHub
            </a>
          </div>
        </details>
      ))}
    </div>
  );
}

function Message({ message }) {
  const mine = message.role === 'user';
  const label = LABELS[message.kind];
  return (
    <div className={`flex ${mine ? 'justify-end' : 'justify-start'}`}>
      <div className={`max-w-2xl min-w-0 rounded-lg px-4 py-3 ${
        mine ? 'bg-blue-600 text-white' : 'bg-white text-gray-800 border border-gray-200'
      }`}>
        {label && <span className={`inline-block mb-1 text-xs px-2 py-0.5 rounded-full ${label.style}`}>{label.text}</span>}
        <p className="text-sm whitespace-pre-wrap break-words">{message.content}</p>
        {message.sources?.length > 0 && (
          <Sources
            sources={message.sources}
            title={message.kind === 'search' ? 'Matching passages' : 'Sources'}
            openFirst={message.kind === 'search'}
          />
        )}
      </div>
    </div>
  );
}

export default function ChatInterface({ messages, setMessages }) {
  const [input, setInput] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const endRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }, [messages, isLoading]);

  const send = async (text) => {
    const message = text.trim();
    if (!message || isLoading) return;
    setMessages((previous) => [...previous, { role: 'user', content: message }]);
    setInput('');
    setIsLoading(true);
    try {
      const { response, kind, sources } = await sendMessage(message);
      setMessages((previous) => [...previous, { role: 'assistant', content: response, kind, sources }]);
    } catch (error) {
      const hint = error.status === 401 ? ' Send your message again to start a new one.' : '';
      setMessages((previous) => [...previous, { role: 'assistant', kind: 'error', content: error.message + hint }]);
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="flex flex-col h-[600px] max-h-[75vh] bg-white rounded-xl shadow-sm border border-gray-200">
      <div className="flex-1 overflow-y-auto p-4 space-y-4 bg-gray-50 rounded-t-xl" aria-live="polite">
        {messages.map((message, index) => <Message key={index} message={message} />)}
        {isLoading && <p className="text-sm text-gray-500">Searching and writing…</p>}
        <div ref={endRef} />
      </div>

      <div className="border-t border-gray-200 p-4 rounded-b-xl">
        <form className="flex gap-2" onSubmit={(event) => { event.preventDefault(); send(input); }}>
          <input
            type="text"
            value={input}
            onChange={(event) => setInput(event.target.value)}
            maxLength={1000}
            aria-label="Your question"
            placeholder="Ask about a project…"
            className="flex-1 min-w-0 px-4 py-2.5 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 text-sm"
          />
          <button
            type="submit"
            disabled={isLoading || !input.trim()}
            className="px-6 py-2.5 bg-gradient-to-r from-blue-600 to-purple-600 text-white rounded-lg hover:opacity-90 disabled:opacity-50 disabled:cursor-not-allowed text-sm font-medium"
          >
            Send
          </button>
        </form>
        <div className="mt-3 flex flex-wrap gap-2">
          {EXAMPLES.map((example) => (
            <button
              key={example}
              onClick={() => send(example)}
              disabled={isLoading}
              className="text-xs text-left text-gray-600 bg-gray-100 hover:bg-gray-200 disabled:opacity-50 px-2 py-1 rounded"
            >
              {example}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
