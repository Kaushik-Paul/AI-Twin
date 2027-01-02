export interface ChatReply {
    response: string;
    session_id: string;
}

interface StreamHandlers {
    onText: (text: string) => void;
    onStatus: (status: string) => void;
}

// Reads the chat events. `onText` gets the whole reply so far; the returned reply is the final one.
export async function readChatReply(response: Response, { onText, onStatus }: StreamHandlers): Promise<ChatReply> {
    if (!response.body || !response.headers.get('content-type')?.includes('text/event-stream')) {
        return response.json();
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let text = '';

    while (true) {
        const { done, value } = await reader.read();
        if (done) throw new Error('Reply ended early');
        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split('\n\n');
        buffer = events.pop() ?? '';

        for (const raw of events) {
            if (!raw.startsWith('data: ')) continue;
            const event = JSON.parse(raw.slice(6));
            if (event.type === 'done') return event;
            if (event.type === 'error') throw new Error('Reply failed');
            if (event.type === 'status') {
                onStatus(event.text);
            } else {
                text = event.type === 'replace' ? event.text : text + event.text;
                onText(text);
            }
        }
    }
}
