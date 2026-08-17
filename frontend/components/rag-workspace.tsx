"use client";

import { CopilotKit } from "@copilotkit/react-core";
import { CopilotChat } from "@copilotkit/react-ui";
import { BookOpenText, ShieldCheck, Sparkles } from "lucide-react";

import { KnowledgePanel } from "@/components/knowledge-panel";

const suggestions = [
  {
    title: "归纳核心内容",
    message: "请归纳当前知识库的核心内容，并按主题组织，同时标注资料来源。",
  },
  {
    title: "查找关键结论",
    message: "知识库中有哪些关键结论、数字或决策？请逐条列出并引用出处。",
  },
  {
    title: "比较不同资料",
    message: "请比较知识库中不同资料对同一主题的观点，指出一致与冲突之处。",
  },
];

export function RagWorkspace() {
  return (
    <CopilotKit runtimeUrl="/api/copilotkit" agent="rag_agent">
      <main className="workspace">
        <KnowledgePanel />
        <section className="chat-shell" aria-label="RAG 问答">
          <header className="chat-header">
            <div>
              <p className="eyebrow">GROUNDED ANSWERS</p>
              <h1>与知识库对话</h1>
            </div>
            <div className="chat-header__meta">
              <span><ShieldCheck size={15} /> 基于资料回答</span>
              <span><BookOpenText size={15} /> 自动引用来源</span>
            </div>
          </header>

          <div className="chat-stage">
            <div className="ambient ambient--one" aria-hidden="true" />
            <div className="ambient ambient--two" aria-hidden="true" />
            <div className="chat-intro" aria-hidden="true">
              <Sparkles size={15} />
              <span>答案由检索、重排后交给模型生成</span>
            </div>
            <CopilotChat
              labels={{
                title: "知舟",
                initial: "你好，我已经准备好了。上传资料后直接提问，我会只依据知识库作答，并在结论后标注来源。",
                placeholder: "询问知识库中的任何内容…",
                stopGenerating: "停止生成",
                regenerateResponse: "重新生成",
              }}
              suggestions={suggestions}
              className="rag-chat"
            />
          </div>
        </section>
      </main>
    </CopilotKit>
  );
}

