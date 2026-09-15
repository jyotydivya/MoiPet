
async function askAI(prompt, config) {
  if (config.aiEnabled && config.apiKey) {
    return askOpenAI(prompt, config.apiKey, config.personality);
  } else {
    return askOffline(prompt);
  }
}

async function askOpenAI(prompt, apiKey, personality) {
  try {
    const response = await fetch('https://api.openai.com/v1/chat/completions', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${apiKey}`
      },
      body: JSON.stringify({
        model: 'gpt-4o-mini',
        messages: [
          { role: 'system', content: personality },
          { role: 'user', content: prompt }
        ],
        max_tokens: 100,
        temperature: 0.7
      })
    });

    if (!response.ok) {
      let errorMsg = "Failed to reach AI.";
      try {
        const errJson = await response.json();
        errorMsg = errJson.error?.message || errorMsg;
      } catch (e) {}
      return `Error: ${errorMsg}`;
    }

    const parsed = await response.json();
    return parsed.choices[0].message.content;
  } catch (error) {
    console.error("OpenAI API Error:", error);
    return "Oops, I couldn't reach the server right now.";
  }
}

function askOffline(prompt) {
  const text = prompt.toLowerCase();
  
  if (text.includes("hi") || text.includes("hello")) {
    return "Hi there! How are you doing?";
  }
  if (text.includes("nice to meet you")) {
    return "Nice to meet you too! I'll be hanging out right here.";
  }
  if (text.includes("how are you")) {
    return "I'm feeling great! Ready to help you stay focused.";
  }
  if (text.includes("tired") || text.includes("stressed")) {
    return "Oh no! Maybe it's time for a quick break? Stretch your legs!";
  }
  if (text.includes("water") || text.includes("thirsty")) {
    return "Yes! Staying hydrated is super important. Go grab a glass!";
  }
  
  const randomResponses = [
    "I'm always here if you need a quick chat.",
    "Make sure to take breaks!",
    "You're doing great, keep it up!",
    "*happily wiggles*"
  ];
  return randomResponses[Math.floor(Math.random() * randomResponses.length)];
}

module.exports = { askAI };
