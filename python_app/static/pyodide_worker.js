// 1. 引入最新版 Pyodide 引擎
importScripts("https://cdn.jsdelivr.net/pyodide/v0.25.1/full/pyodide.js");

// 2. 初始化引擎 (按需加载包)
let pyodideReadyPromise = (async () => {
    let pyodide = await loadPyodide();
    await pyodide.loadPackage(['numpy', 'pandas', 'scipy', 'statsmodels', 'matplotlib', 'micropip']);
    
    // 只有官方重型包都装好了，才能请出 micropip 大管家
    await pyodide.loadPackage('micropip');
    
    // 剥离 await，让沉重的 seaborn 在后台静默安装
    pyodide.runPythonAsync(`
import micropip
await micropip.install('seaborn')
    `).catch(err => console.warn("Seaborn background install failed:", err));
    
    self.postMessage({ type: 'ready' });
    return pyodide;
})();

self.onmessage = async (event) => {
    const { id, code, files } = event.data;
    
    try {
        let pyodide = await pyodideReadyPromise;
        
        // 3. 将主线程传来的文件（如 CSV）写入 Worker 的虚拟内存
        if (files) {
            for (const [filename, content] of Object.entries(files)) {
                pyodide.FS.writeFile(filename, content);
            }
        }

        // 4. 重定向 Python 的 print 输出到主线程的控制台
        let outputText = "";
        pyodide.setStdout({ batched: (msg) => { 
            outputText += msg + '\n'; 
            self.postMessage({ type: 'stdout', id: id, message: msg + '\n' });
        }});

        // 5. 注入一个给 Python 调用的进度回传函数
        self.reportProgress = (percent) => {
            self.postMessage({ type: 'progress', id: id, value: percent });
        };

        let result;
        if (code) {
            // 6. 动态安装可能缺失的库 (如 seaborn, lifelines)
            await pyodide.loadPackagesFromImports(code);

            // 7. 终极执行
            result = await pyodide.runPythonAsync(code);
            
            // 【关键修复】：使用新版 API 检查并销毁 PyProxy 对象，防止内存溢出
            if (pyodide.ffi && pyodide.ffi.PyProxy && result instanceof pyodide.ffi.PyProxy) {
                result.destroy();
            } else if (pyodide.isPyProxy && pyodide.isPyProxy(result)) { // 兼容旧版容错
                result.destroy();
            }
        }
        
        // 确保发送回主线程的只有纯文本字符串！
        self.postMessage({ 
            type: 'success', 
            id: id, 
            result: outputText // 这里必须是你拦截捕获的纯文本控制台输出
        });

    } catch (error) {
        self.postMessage({ type: 'error', id: id, error: error.message });
    }
};
