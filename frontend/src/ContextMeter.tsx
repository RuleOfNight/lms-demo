import type { Turn } from "./Chat";

// Same limit and same count as backend/followup.py, which has the final say.
export const contextWindow = 3000;
const tokens = (text: string) => Math.ceil(Array.from(text).length / 2.5);

/** Every message of the chat. Errors are left out: they hold nothing to build on. */
export const history = (turns: Turn[]) =>
  turns
    .filter((turn) => turn.ms !== undefined && !turn.failed)
    .map(({ question, reply }) => ({ question, answer: reply }));

export const usedTokens = (turns: Turn[]) =>
  history(turns).reduce(
    (sum, x) => sum + tokens(x.question) + tokens(x.answer),
    0,
  );

export const isFull = (turns: Turn[]) => usedTokens(turns) >= contextWindow;

const count = (value: number) => value.toLocaleString("vi-VN");

/** A small ring that fills up as the chat gets longer. */
export function ContextMeter({ turns }: { turns: Turn[] }) {
  const used = usedTokens(turns);
  if (!used) return null;
  const percent = Math.min(
    100,
    Math.max(1, Math.round((used / contextWindow) * 100)),
  );
  const label = `Đoạn chat đã dùng ${percent}% ngữ cảnh, còn ${100 - percent}%. Khoảng ${count(used)} trên ${count(contextWindow)} token.`;
  return (
    <span
      className={"contextMeter" + (percent >= 80 ? " high" : "")}
      role="img"
      aria-label={label}
      tabIndex={0}
    >
      <svg viewBox="0 0 20 20" aria-hidden="true">
        <circle cx="10" cy="10" r="7.5" />
        <circle
          cx="10"
          cy="10"
          r="7.5"
          pathLength={100}
          strokeDasharray={`${percent} 100`}
        />
      </svg>
      <span className="contextTip" aria-hidden="true">
        <span>Ngữ cảnh đoạn chat</span>
        <b>
          Đã dùng {percent}% (còn {100 - percent}%)
        </b>
        <span>
          Khoảng {count(used)} / {count(contextWindow)} token
        </span>
      </span>
    </span>
  );
}

/** Shown above the input when the chat is nearly full, and when it is. */
export function ContextNotice({
  turns,
  fresh,
}: {
  turns: Turn[];
  fresh: () => void;
}) {
  const used = usedTokens(turns);
  if (used < contextWindow * 0.8) return null;
  return (
    <div className="contextNotice" role="status">
      <span>
        {used >= contextWindow
          ? "Đoạn chat này đã đầy."
          : "Đoạn chat sắp đầy. Đổi chủ đề thì nên mở đoạn mới."}
      </span>
      <button type="button" onClick={fresh}>
        Đoạn chat mới
      </button>
    </div>
  );
}
