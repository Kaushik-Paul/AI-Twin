'use client';

import { useState, useRef, useEffect } from 'react';
import {
    Send, Bot, User, Sparkles, FileText, Briefcase, FolderGit2, CalendarClock, MessageSquare,
    type LucideIcon,
} from 'lucide-react';
import MarkdownMessage from './MarkdownMessage';
import { readChatReply } from '@/lib/chatStream';

interface Message {
    id: string;
    role: 'user' | 'assistant';
    content: string;
    timestamp: Date;
}

const SUGGESTIONS = [
    "Tell me about your experience",
    "What tech stack do you use?",
    "What are you working on now?",
];

interface ChatAction {
    icon: LucideIcon;
    label: string;
    description: string;
    text: string;
    // Drafts wait in the input for the visitor to finish; the rest are sent right away.
    isDraft: boolean;
}

const ACTIONS: ChatAction[] = [
    {
        icon: FileText,
        label: 'Get my resume',
        description: 'Sent to your email as a PDF',
        text: 'Please email me your resume at ',
        isDraft: true,
    },
    {
        icon: Briefcase,
        label: 'Check job fit',
        description: 'Paste a job description',
        text: 'How well do you fit this role?\n\n',
        isDraft: true,
    },
    {
        icon: FolderGit2,
        label: 'See live projects',
        description: 'Demos and source code',
        text: 'Show me your live projects',
        isDraft: false,
    },
    {
        icon: CalendarClock,
        label: 'Set up a call',
        description: 'Share a few times that suit you',
        text: "I'd like to set up a call",
        isDraft: false,
    },
    {
        icon: MessageSquare,
        label: 'Leave a message',
        description: 'Goes straight to my inbox',
        text: 'Please pass this message on to Kaushik: ',
        isDraft: true,
    },
];

export default function Twin() {
    const [messages, setMessages] = useState<Message[]>([]);
    const [input, setInput] = useState('');
    const [isLoading, setIsLoading] = useState(false);
    const [status, setStatus] = useState('');
    const [sessionId, setSessionId] = useState<string>('');
    const [warmupDone, setWarmupDone] = useState(false);
    const messagesEndRef = useRef<HTMLDivElement>(null);
    const inputRef = useRef<HTMLTextAreaElement>(null);

    const scrollToBottom = () => {
        messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    };

    useEffect(() => {
        // Warm up the lambda
        const warmUp = async () => {
            try {
                await fetch(
                    `${process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'}/health`, {
                    headers: {
                        'x-api-key': `${process.env.NEXT_PUBLIC_HEALTH_ENDPOINT_API_KEY}`
                    }
                });
            } catch (error) {
                console.error('Warm-up failed:', error);
            } finally {
                setWarmupDone(true);
            }
        };
        warmUp();
    }, []);

    useEffect(() => {
        if (messages.length > 0) scrollToBottom();
    }, [messages]);

    useEffect(() => {
        // Grow with the text, up to the max height set in CSS
        const field = inputRef.current;
        if (!field) return;
        field.style.height = 'auto';
        field.style.height = `${field.scrollHeight}px`;
    }, [input]);

    const runAction = (action: ChatAction) => {
        if (!action.isDraft) {
            sendMessage(action.text);
            return;
        }
        // Keep anything already typed, such as a job description pasted first
        const typed = ACTIONS.some((a) => a.text.trim() === input.trim()) ? '' : input;
        const draft = typed.startsWith(action.text) ? typed : action.text + typed;
        setInput(draft);
        setTimeout(() => {
            const field = inputRef.current;
            field?.focus();
            field?.setSelectionRange(draft.length, draft.length);
        }, 0);
    };

    const sendMessage = async (overrideInput?: string) => {
        const messageText = overrideInput ?? input;
        if (!warmupDone || !messageText.trim() || isLoading) return;

        const userMessage: Message = {
            id: Date.now().toString(),
            role: 'user',
            content: messageText,
            timestamp: new Date(),
        };

        setMessages(prev => [...prev, userMessage]);
        // A one-tap action must not discard a half-written message
        if (overrideInput === undefined) setInput('');
        setIsLoading(true);

        const replyId = `${userMessage.id}-reply`;
        // An empty reply is removed, which brings the typing indicator back
        const showReply = (content: string) => {
            setMessages(prev => [
                ...prev.filter(m => m.id !== replyId),
                ...(content ? [{ id: replyId, role: 'assistant' as const, content, timestamp: new Date() }] : []),
            ]);
        };

        try {
            const response = await fetch(
                `${process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'}/chat`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'x-api-key': `${process.env.NEXT_PUBLIC_CHAT_ENDPOINT_API_KEY}`
                },
                body: JSON.stringify({
                    message: userMessage.content,
                    session_id: sessionId || undefined,
                    stream: true,
                }),
            });

            if (!response.ok) throw new Error('Failed to send message');

            const data = await readChatReply(response, { onText: showReply, onStatus: setStatus });
            if (!sessionId) {
                setSessionId(data.session_id);
            }
            showReply(data.response);
        } catch (error) {
            console.error('Error:', error);
            showReply('Sorry, I encountered an error. Please try again.');
        } finally {
            setIsLoading(false);
            setStatus('');
            // Refocus the input after message is sent
            setTimeout(() => {
                inputRef.current?.focus();
            }, 100);
        }
    };

    const handleKeyPress = (e: React.KeyboardEvent) => {
        if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && warmupDone) {
            e.preventDefault();
            sendMessage();
        }
    };

    return (
        <div className="flex flex-col h-full" style={{ background: 'var(--bg-primary)' }}>
            {/* Header */}
            <div
                className="glass-surface px-6 py-4 flex items-center gap-3"
                style={{ borderBottom: '1px solid var(--border-subtle)' }}
            >
                <div className="relative">
                    <div
                        className="w-9 h-9 rounded-xl flex items-center justify-center"
                        style={{ background: 'var(--accent-muted)' }}
                    >
                        <Bot className="w-5 h-5" style={{ color: 'var(--accent)' }} />
                    </div>
                    {/* Status dot */}
                    <div
                        className="absolute -bottom-0.5 -right-0.5 w-3 h-3 rounded-full border-2"
                        style={{
                            background: 'var(--accent)',
                            borderColor: 'var(--bg-primary)',
                            boxShadow: '0 0 6px var(--accent-glow)',
                        }}
                    />
                </div>
                <div>
                    <h2
                        className="text-base font-semibold"
                        style={{ color: 'var(--text-primary)' }}
                    >
                        Kaushik Paul
                    </h2>
                    <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
                        AI Digital Twin • Career Conversation
                    </p>
                </div>
            </div>

            {/* Messages Area */}
            <div className="flex-1 overflow-y-auto px-4 py-6 space-y-5 sm:px-6">
                {/* Empty State */}
                {messages.length === 0 && (
                    <div className="flex flex-col items-center justify-center min-h-full gap-4 sm:gap-6 select-none">
                        {/* Floating icon with glow ring */}
                        <div className="relative animate-float hidden sm:block">
                            <div
                                className="absolute inset-0 rounded-full animate-glow-ring"
                                style={{
                                    background: 'radial-gradient(circle, var(--accent-glow) 0%, transparent 70%)',
                                    transform: 'scale(2)',
                                }}
                            />
                            <div
                                className="relative w-16 h-16 rounded-2xl flex items-center justify-center"
                                style={{ background: 'var(--accent-muted)', border: '1px solid var(--user-bubble-border)' }}
                            >
                                <Sparkles className="w-8 h-8" style={{ color: 'var(--accent)' }} />
                            </div>
                        </div>

                        <div className="text-center">
                            <p className="text-lg font-medium" style={{ color: 'var(--text-primary)' }}>
                                Hello! I&apos;m Kaushik&apos;s Digital Twin
                            </p>
                            <p className="text-sm mt-1" style={{ color: 'var(--text-muted)' }}>
                                Ask about my work, or pick something I can do for you
                            </p>
                        </div>

                        {/* Suggestion Chips */}
                        <div className="flex flex-wrap justify-center gap-2 max-w-2xl">
                            {SUGGESTIONS.map((s) => (
                                <button
                                    key={s}
                                    className="suggestion-chip px-3.5 py-2 rounded-full text-sm"
                                    style={{ color: 'var(--text-secondary)' }}
                                    onClick={() => sendMessage(s)}
                                    disabled={!warmupDone || isLoading}
                                >
                                    {s}
                                </button>
                            ))}
                        </div>

                        {/* Things the twin can do */}
                        <div className="grid grid-cols-2 gap-2 w-full max-w-lg">
                            {ACTIONS.map((action) => (
                                <button
                                    key={action.label}
                                    className="suggestion-chip action-card flex items-center gap-2.5 sm:gap-3 px-3 sm:px-3.5 py-2.5 rounded-xl text-left"
                                    onClick={() => runAction(action)}
                                    disabled={isLoading || (!action.isDraft && !warmupDone)}
                                >
                                    <action.icon className="w-4 h-4 flex-shrink-0" style={{ color: 'var(--accent)' }} />
                                    <span>
                                        <span className="block text-sm font-medium" style={{ color: 'var(--text-primary)' }}>
                                            {action.label}
                                        </span>
                                        <span className="hidden min-[420px]:block text-xs" style={{ color: 'var(--text-muted)' }}>
                                            {action.description}
                                        </span>
                                    </span>
                                </button>
                            ))}
                        </div>
                    </div>
                )}

                {/* Message Bubbles */}
                {messages.map((message) => (
                    <div
                        key={message.id}
                        className={`flex gap-3 animate-fade-in-up ${message.role === 'user' ? 'justify-end' : 'justify-start'
                            }`}
                    >
                        {/* Bot avatar */}
                        {message.role === 'assistant' && (
                            <div className="flex-shrink-0 pt-1">
                                <div
                                    className="w-8 h-8 rounded-lg flex items-center justify-center"
                                    style={{ background: 'var(--accent-muted)' }}
                                >
                                    <Bot className="w-4 h-4" style={{ color: 'var(--accent)' }} />
                                </div>
                            </div>
                        )}

                        <div
                            className={`max-w-[75%] min-w-0 rounded-2xl px-4 py-3 ${message.role === 'user' ? 'message-user' : 'message-bot'
                                }`}
                        >
                            {message.role === 'assistant' ? (
                                <div className="prose-chat">
                                    <MarkdownMessage content={message.content} />
                                </div>
                            ) : (
                                <p
                                    className="whitespace-pre-wrap break-words text-[0.9375rem] leading-relaxed"
                                    style={{ color: 'var(--text-primary)' }}
                                >
                                    {message.content}
                                </p>
                            )}
                            <p
                                className="text-[0.6875rem] mt-2 opacity-50"
                                style={{ color: message.role === 'user' ? 'var(--accent)' : 'var(--text-muted)' }}
                            >
                                {message.timestamp.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                            </p>
                        </div>

                        {/* User avatar */}
                        {message.role === 'user' && (
                            <div className="flex-shrink-0 pt-1">
                                <div
                                    className="w-8 h-8 rounded-lg flex items-center justify-center"
                                    style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-default)' }}
                                >
                                    <User className="w-4 h-4" style={{ color: 'var(--text-secondary)' }} />
                                </div>
                            </div>
                        )}
                    </div>
                ))}

                {/* Typing Indicator */}
                {isLoading && messages.at(-1)?.role === 'user' && (
                    <div className="flex gap-3 justify-start animate-fade-in-up">
                        <div className="flex-shrink-0 pt-1">
                            <div
                                className="w-8 h-8 rounded-lg flex items-center justify-center"
                                style={{ background: 'var(--accent-muted)' }}
                            >
                                <Bot className="w-4 h-4" style={{ color: 'var(--accent)' }} />
                            </div>
                        </div>
                        <div className="message-bot rounded-2xl px-5 py-4">
                            <div className="flex items-center space-x-1.5">
                                <div
                                    className="w-2 h-2 rounded-full typing-dot"
                                    style={{ background: 'var(--accent)' }}
                                />
                                <div
                                    className="w-2 h-2 rounded-full typing-dot"
                                    style={{ background: 'var(--accent)' }}
                                />
                                <div
                                    className="w-2 h-2 rounded-full typing-dot"
                                    style={{ background: 'var(--accent)' }}
                                />
                                {status && (
                                    <span className="pl-1.5 text-sm" style={{ color: 'var(--text-muted)' }}>
                                        {status}
                                    </span>
                                )}
                            </div>
                        </div>
                    </div>
                )}

                <div ref={messagesEndRef} />
            </div>

            {/* Input Bar */}
            <div
                className="px-4 py-4 sm:px-6"
                style={{ borderTop: '1px solid var(--border-subtle)' }}
            >
                {/* Keep the actions in reach once the welcome screen is gone */}
                {messages.length > 0 && (
                    <div className="action-row flex gap-2 max-w-4xl mx-auto mb-3 overflow-x-auto">
                        {ACTIONS.map((action) => (
                            <button
                                key={action.label}
                                className="suggestion-chip flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs whitespace-nowrap flex-shrink-0"
                                style={{ color: 'var(--text-secondary)' }}
                                title={action.description}
                                onClick={() => runAction(action)}
                                disabled={isLoading}
                            >
                                <action.icon className="w-3.5 h-3.5" style={{ color: 'var(--accent)' }} />
                                {action.label}
                            </button>
                        ))}
                    </div>
                )}
                <div
                    className="flex gap-3 items-end max-w-4xl mx-auto rounded-2xl px-4 py-2"
                    style={{
                        background: 'var(--input-wrapper-bg)',
                        border: '1px solid var(--border-default)',
                    }}
                >
                    <textarea
                        ref={inputRef}
                        rows={1}
                        aria-label="Message"
                        value={input}
                        onChange={(e) => setInput(e.target.value)}
                        onKeyDown={handleKeyPress}
                        placeholder={warmupDone ? "Ask me anything..." : "Warming up, please wait..."}
                        className="flex-1 min-w-0 max-h-40 py-1.5 resize-none bg-transparent outline-none text-[0.9375rem] leading-normal placeholder:opacity-40"
                        style={{ color: 'var(--text-primary)' }}
                        disabled={isLoading}
                        autoFocus
                    />
                    <button
                        onClick={() => sendMessage()}
                        disabled={!warmupDone || !input.trim() || isLoading}
                        title={!warmupDone ? 'Please wait few seconds, chat warming up' : undefined}
                        className="send-btn w-9 h-9 rounded-xl flex items-center justify-center flex-shrink-0"
                    >
                        <Send className="w-4 h-4 text-white" />
                    </button>
                </div>
            </div>
        </div>
    );
}