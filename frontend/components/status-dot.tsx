type StatusDotProps = {
  ready: boolean;
  label: string;
};

export function StatusDot({ ready, label }: StatusDotProps) {
  return (
    <span className={`status-pill ${ready ? "status-pill--ready" : "status-pill--warning"}`}>
      <span className="status-pill__dot" aria-hidden="true" />
      {label}
    </span>
  );
}

