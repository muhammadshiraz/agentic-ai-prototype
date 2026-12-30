import React, { useState } from 'react';
import ChatInterface, { GREETING } from './components/ChatInterface';
import SessionPanel from './components/SessionPanel';

const TABS = [
  { id: 'chat', label: 'Chat' },
  { id: 'session', label: 'My session' },
];

export default function App() {
  const [activeTab, setActiveTab] = useState('chat');
  // Held here so switching tabs does not lose the conversation.
  const [messages, setMessages] = useState([GREETING]);

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="bg-white shadow-sm border-b border-gray-200 sticky top-0 z-10">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 py-4 flex items-center gap-3">
          <div className="w-8 h-8 shrink-0 bg-gradient-to-r from-blue-600 to-purple-600 rounded-lg flex items-center justify-center">
            <span className="text-white font-bold text-lg">AI</span>
          </div>
          <h1 className="text-xl font-semibold text-gray-900">Agentic AI Prototype</h1>
          <span className="hidden sm:inline text-xs bg-green-100 text-green-800 px-2 py-1 rounded-full">
            Answers with sources
          </span>
        </div>
      </header>

      <div className="max-w-5xl mx-auto px-4 sm:px-6 py-6">
        <nav className="border-b border-gray-200 mb-6 flex space-x-8" aria-label="Sections">
          {TABS.map(({ id, label }) => (
            <button
              key={id}
              onClick={() => setActiveTab(id)}
              aria-current={activeTab === id ? 'page' : undefined}
              className={`-mb-px py-2 px-1 border-b-2 text-sm font-medium ${
                activeTab === id
                  ? 'border-blue-500 text-blue-600'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
              }`}
            >
              {label}
            </button>
          ))}
        </nav>
        <main>
          {activeTab === 'chat' && <ChatInterface messages={messages} setMessages={setMessages} />}
          {activeTab === 'session' && <SessionPanel onDeleted={() => setMessages([GREETING])} />}
        </main>
      </div>
    </div>
  );
}
