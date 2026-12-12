// Ilustraciones originales (vectores simples de colinas y vegetación).

export function PaisajeLogin({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 320 200" className={className} aria-hidden role="presentation">
      <circle cx="232" cy="52" r="28" fill="#D9C9A0" />
      <path d="M0 150 C60 70 110 60 160 130 C200 70 260 50 320 120 V200 H0Z" fill="#9BB089" />
      <path d="M0 165 C70 110 130 120 180 160 C230 125 280 120 320 150 V200 H0Z" fill="#658357" />
      <path d="M0 185 C90 150 200 150 320 180 V200 H0Z" fill="#C3D1B5" />
      <g stroke="#F6F3EA" strokeWidth="2" strokeLinecap="round" fill="none">
        <path d="M156 132 v-26 M156 116 c6-2 10-7 10-13 M156 122 c-6-2-9-6-9-11" />
      </g>
    </svg>
  );
}

export function PaisajeBienvenida({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 160 100" className={className} aria-hidden role="presentation">
      <circle cx="122" cy="24" r="12" fill="#D9C9A0" />
      <path d="M0 80 C30 30 60 30 80 70 C100 35 130 30 160 70 V100 H0Z" fill="#9BB089" />
      <path d="M0 92 C40 70 110 68 160 88 V100 H0Z" fill="#234D36" />
      <g stroke="#F6F3EA" strokeWidth="1.6" strokeLinecap="round" fill="none">
        <path d="M80 70 v-16 M80 60 c4-1 7-4 7-9 M80 64 c-4-1-6-4-6-8" />
      </g>
    </svg>
  );
}
