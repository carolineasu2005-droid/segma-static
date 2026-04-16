/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import React from 'react';

export default function App() {
  return (
    <div className="min-h-screen bg-slate-50 flex flex-col items-center justify-center p-6 font-sans">
      <div className="max-w-2xl w-full bg-white rounded-2xl shadow-sm border border-slate-200 p-8 text-center">
        <div className="w-16 h-16 bg-indigo-100 text-indigo-600 rounded-2xl flex items-center justify-center mx-auto mb-6">
          <svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="m18 16 4-4-4-4"/><path d="m6 8-4 4 4 4"/><path d="m14.5 4-5 16"/></svg>
        </div>
        <h1 className="text-2xl font-bold text-slate-800 mb-4">Python 项目框架已生成</h1>
        <p className="text-slate-600 mb-6 leading-relaxed">
          您请求的 <strong>实证研究 AI 统计助教 (FastAPI + Vanilla JS)</strong> 项目代码已经成功生成在 <code className="bg-slate-100 px-2 py-1 rounded text-sm text-pink-600">/python_app</code> 目录下。
        </p>
        
        <div className="bg-amber-50 border border-amber-200 rounded-xl p-5 text-left mb-8">
          <h3 className="font-semibold text-amber-800 mb-2 flex items-center gap-2">
            <svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/></svg>
            环境提示
          </h3>
          <p className="text-amber-700 text-sm">
            当前 AI Studio 预览环境是一个 Node.js (React/Vite) 环境，无法直接运行 Python FastAPI 后端。
          </p>
        </div>

        <div className="text-left bg-slate-50 rounded-xl p-6 border border-slate-200">
          <h3 className="font-semibold text-slate-800 mb-4">如何在本地运行：</h3>
          <ol className="list-decimal list-inside space-y-3 text-sm text-slate-600 font-mono">
            <li>cd python_app</li>
            <li>pip install -r requirements.txt</li>
            <li>cp .env.example .env <span className="text-slate-400"># 并填入 GROK_API_KEY</span></li>
            <li>python main.py</li>
            <li>打开浏览器访问 <a href="http://localhost:8000" className="text-indigo-600 hover:underline" target="_blank" rel="noreferrer">http://localhost:8000</a></li>
          </ol>
        </div>
      </div>
    </div>
  );
}
