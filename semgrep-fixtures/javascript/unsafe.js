const userInput = getUntrustedInput();

// ruleid: jarvis.javascript.dynamic-eval
eval(userInput);

// ruleid: jarvis.javascript.dynamic-function
const generated = new Function(userInput);

// ruleid: jarvis.javascript.document-write
document.write(userInput);

// ruleid: jarvis.javascript.html-insertion-sink
container.innerHTML = userInput;

// ruleid: jarvis.javascript.html-insertion-sink
container.outerHTML = userInput;

// ruleid: jarvis.javascript.html-insertion-sink
container.insertAdjacentHTML("beforeend", userInput);
