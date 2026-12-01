interface IconProps {
  className?: string;
}

/**
 * Ilustrasi 2D untuk hero Page Efek Samping (selaras dengan gaya Katalog Obat).
 * Memuat botol obat berlabel "SIDE EFFECT", blister kapsul, dua kapsul lepas,
 * dan segitiga peringatan klinis.
 */
export function SideEffectIllustration({ className }: IconProps) {
  const blisterRows = [-44, -15, 14, 43];

  return (
    <svg
      width="320"
      height="280"
      viewBox="0 0 320 280"
      role="img"
      aria-label="Ilustrasi botol obat efek samping, blister kapsul, dan tanda peringatan"
      className={className}
    >
      {/* Lingkaran konsentris latar (selaras dengan Katalog Obat) */}
      <circle cx="164" cy="142" r="126" fill="#235C43" />
      <circle cx="164" cy="142" r="90" fill="#2C6B50" />

      {/* Titik-titik aksen dekoratif */}
      <circle cx="52" cy="48" r="12" fill="#F2784B" />
      <circle cx="84" cy="44" r="4.5" fill="#F2784B" />
      <circle cx="204" cy="22" r="7" fill="#D5E8DD" />
      <circle cx="288" cy="80" r="4.5" fill="#F2784B" />
      <circle cx="268" cy="134" r="5.5" fill="#FFFFFF" />
      <circle cx="298" cy="216" r="4.5" fill="#F2784B" />
      <circle cx="38" cy="204" r="7" fill="#D5E8DD" />

      {/* Blister pack miring di belakang kiri botol */}
      <g transform="translate(94 152) rotate(-28)">
        <rect x="-46" y="-74" width="92" height="148" rx="10" fill="#FFFFFF" />
        <rect x="36" y="-74" width="10" height="148" rx="4" fill="#DCE5EC" />
        <line
          x1="0"
          y1="-62"
          x2="0"
          y2="62"
          stroke="#1A4B36"
          strokeWidth="2.4"
          strokeLinecap="round"
        />
        {blisterRows.map((ry) => (
          <g key={ry}>
            {/* Kolom kiri blister (sejajar orientasi blister pack) */}
            <g transform={`translate(-22 ${ry})`}>
              <path d="M0 -6 H-10 A6 6 0 0 0 -10 6 H0 Z" fill="#2A467D" />
              <path d="M0 -6 H10 A6 6 0 0 1 10 6 H0 Z" fill="#F2784B" />
            </g>
            {/* Kolom kanan blister */}
            <g transform={`translate(20 ${ry})`}>
              <path d="M0 -6 H-10 A6 6 0 0 0 -10 6 H0 Z" fill="#2A467D" />
              <path d="M0 -6 H10 A6 6 0 0 1 10 6 H0 Z" fill="#F2784B" />
            </g>
          </g>
        ))}
      </g>

      {/* Botol obat utama di tengah */}
      <g>
        {/* Alas bayangan bawah botol */}
        <path
          d="M114 78 H218 V238 C218 249 194 256 166 256 C138 256 114 249 114 238 Z"
          fill="#1C2E63"
        />
        {/* Badan botol biru tua */}
        <path
          d="M114 78 H218 V228 C218 239 194 246 166 246 C138 246 114 239 114 228 Z"
          fill="#28467E"
        />
        {/* Sisi kanan lebih gelap */}
        <path
          d="M203 78 H218 V228 C218 236 211 241 203 243 Z"
          fill="#1C2E63"
        />
        {/* Bayangan leher di bawah tutup */}
        <path
          d="M114 72 C114 82 138 88 166 88 C194 88 218 82 218 72 V84 C218 94 194 100 166 100 C138 100 114 94 114 84 Z"
          fill="#1C2E63"
        />

        {/* Label putih membungkus depan botol */}
        <path
          d="M114 116 C134 126 178 128 206 123 V204 C178 210 134 208 114 198 Z"
          fill="#FFFFFF"
        />
        {/* Pita oranye label "SIDE EFFECT" mengikuti lengkung botol */}
        <defs>
          <path id="se-bottle-curve" d="M119 147 Q159 156 201 151" />
        </defs>
        <path
          d="M118 129 C138 138 176 140 202 135 V161 C176 166 138 164 118 155 Z"
          fill="#F2784B"
        />
        <text
          fill="#0F172A"
          fontSize="11.2"
          fontWeight="800"
          fontFamily="Plus Jakarta Sans, system-ui, sans-serif"
          letterSpacing="0.35"
        >
          <textPath href="#se-bottle-curve" startOffset="50%" textAnchor="middle">
            SIDE EFFECT
          </textPath>
        </text>

        {/* Tutup botol putih bergerigi */}
        <path
          d="M110 52 V71 C110 81 135 88 166 88 C197 88 222 81 222 71 V52 Z"
          fill="#FFFFFF"
        />
        <path
          d="M110 52 V71 C110 81 135 88 166 88 C197 88 222 81 222 71 V52"
          fill="none"
          stroke="#1A4B36"
          strokeWidth="2.2"
        />
        <line x1="122" y1="62" x2="122" y2="79" stroke="#1A4B36" strokeWidth="2.2" />
        <line x1="136" y1="65" x2="136" y2="84" stroke="#1A4B36" strokeWidth="2.2" />
        <line x1="151" y1="67" x2="151" y2="87" stroke="#1A4B36" strokeWidth="2.2" />
        <line x1="166" y1="68" x2="166" y2="88" stroke="#1A4B36" strokeWidth="2.2" />
        <line x1="181" y1="67" x2="181" y2="87" stroke="#1A4B36" strokeWidth="2.2" />
        <line x1="196" y1="65" x2="196" y2="84" stroke="#1A4B36" strokeWidth="2.2" />
        <line x1="210" y1="62" x2="210" y2="79" stroke="#1A4B36" strokeWidth="2.2" />
        <ellipse
          cx="166"
          cy="52"
          rx="56"
          ry="16"
          fill="#FFFFFF"
          stroke="#1A4B36"
          strokeWidth="2.2"
        />
      </g>

      {/* Dua kapsul lepas di kiri bawah botol */}
      <g transform="translate(88 230) rotate(-18)">
        <path d="M0 -13 H-25 A13 13 0 0 0 -25 13 H0 Z" fill="#F2784B" />
        <path d="M0 -13 H25 A13 13 0 0 1 25 13 H0 Z" fill="#FFFFFF" />
      </g>
      <g transform="translate(116 254) rotate(-4)">
        <path d="M0 -11 H-19 A11 11 0 0 0 -19 11 H0 Z" fill="#212B63" />
        <path d="M0 -11 H19 A11 11 0 0 1 19 11 H0 Z" fill="#F4A922" />
      </g>

      {/* Segitiga peringatan di kanan bawah */}
      <g>
        <path
          d="M233 174 Q239 164 245 174 L285 244 Q291 254 279 254 H199 Q187 254 193 244 Z"
          fill="#F2643E"
        />
        <path d="M234.5 196 H243.5 L242 225 H236 Z" fill="#FFFFFF" />
        <circle cx="239" cy="238" r="5.2" fill="#FFFFFF" />
      </g>
    </svg>
  );
}

/**
 * Ilustrasi 2D untuk hero Page Cek Interaksi Obat (selaras dengan gaya Katalog Obat).
 * Memuat panah siklus interaksi di tengah, tablet putih berbelah, kapsul dua warna,
 * tablet kuning lembut, dan lencana peringatan tanda seru.
 */
export function InteractionIllustration({ className }: IconProps) {
  return (
    <svg
      width="320"
      height="280"
      viewBox="0 0 320 280"
      role="img"
      aria-label="Ilustrasi interaksi multi-obat dengan panah siklus dan tanda peringatan"
      className={className}
    >
      {/* Lingkaran konsentris latar */}
      <circle cx="160" cy="140" r="126" fill="#235C43" />
      <circle cx="160" cy="140" r="88" fill="#2C6B50" />

      {/* Titik-titik aksen dekoratif */}
      <circle cx="62" cy="34" r="11" fill="#F2784B" />
      <circle cx="94" cy="30" r="4" fill="#F2784B" />
      <circle cx="160" cy="52" r="6.5" fill="#B7DEC9" />
      <circle cx="256" cy="28" r="6" fill="#FFFFFF" />
      <circle cx="290" cy="68" r="4" fill="#F2784B" />
      <circle cx="72" cy="160" r="6.5" fill="#B7DEC9" />
      <circle cx="242" cy="148" r="7.5" fill="#FFFFFF" />
      <circle cx="28" cy="200" r="6.5" fill="#FFFFFF" />
      <circle cx="192" cy="206" r="6.5" fill="#B7DEC9" />
      <circle cx="208" cy="254" r="4.5" fill="#F2784B" />

      {/* Panah siklus interaksi putih di tengah */}
      <g>
        {/* Panah lengkung atas searah jarum jam -> kanan bawah */}
        <path
          d="M124 122 A38 38 0 0 1 196 122"
          fill="none"
          stroke="#FFFFFF"
          strokeWidth="15"
          strokeLinecap="butt"
        />
        <polygon points="175,119 217,119 196,147" fill="#FFFFFF" />

        {/* Panah lengkung bawah searah jarum jam -> kiri atas */}
        <path
          d="M196 156 A38 38 0 0 1 124 156"
          fill="none"
          stroke="#FFFFFF"
          strokeWidth="15"
          strokeLinecap="butt"
        />
        <polygon points="103,159 145,159 124,131" fill="#FFFFFF" />
      </g>

      {/* Tablet putih berbelah di kiri atas */}
      <g transform="translate(62 92) rotate(-42)">
        <ellipse cx="5" cy="9" rx="43" ry="29" fill="#2E4A7D" />
        <ellipse cx="0" cy="0" rx="43" ry="29" fill="#FFFFFF" />
        <line
          x1="-40"
          y1="-1"
          x2="40"
          y2="-1"
          stroke="#284373"
          strokeWidth="5.2"
          strokeLinecap="round"
        />
      </g>

      {/* Kapsul dua warna (biru tua + oranye) di kanan atas */}
      <g transform="translate(248 90) rotate(52)">
        <path d="M0 -27 H-23 A27 27 0 0 0 -23 27 H0 Z" fill="#2E4A7D" />
        <path d="M0 -27 H23 A27 27 0 0 1 23 27 H0 Z" fill="#F2784B" />
      </g>

      {/* Tablet bulat pipih krem-kuning di kiri bawah */}
      <g transform="translate(100 222) rotate(14)">
        <path d="M-43 0 V13 A43 21 0 0 0 43 13 V0 Z" fill="#F2D27C" />
        <ellipse cx="0" cy="0" rx="43" ry="21" fill="#FDE9AE" />
      </g>

      {/* Lencana lingkaran merah-oranye dengan tanda seru di kanan bawah */}
      <g>
        <circle cx="260" cy="214" r="36" fill="#E8523E" />
        <path d="M254.5 191 H265.5 L264 219 H256 Z" fill="#FFFFFF" />
        <circle cx="260" cy="231" r="5.5" fill="#FFFFFF" />
      </g>
    </svg>
  );
}

/**
 * RefIkon1: Ikon outline kaca pembesar berisi kapsul (Kartu "Cari Obat & Baca Monograf").
 */
export function CatalogSearchIcon({ className }: IconProps) {
  return (
    <svg
      viewBox="0 0 64 64"
      fill="none"
      stroke="currentColor"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
    >
      <circle cx="28" cy="28" r="20" strokeWidth="3.2" />
      <path
        d="M44.2 40.6 L55.4 51.8 A2.8 2.8 0 0 1 51.4 55.8 L40.2 44.6"
        strokeWidth="3.2"
      />
      <g transform="rotate(-45 28 28)">
        <rect x="14" y="20" width="28" height="16" rx="8" strokeWidth="3" />
        <line x1="28" y1="20" x2="28" y2="36" strokeWidth="3" />
        <path d="M32 24.4 H35 A3.6 3.6 0 0 1 38.6 28" strokeWidth="2.4" />
      </g>
    </svg>
  );
}

/**
 * RefIkon2 (Kiri): Ikon outline botol obat "SIDE EFFECT", blister pil, kapsul,
 * dan segitiga peringatan (Kartu "Lacak Pemicu Efek Samping").
 */
export function SideEffectIcon({ className }: IconProps) {
  return (
    <svg
      viewBox="0 0 64 64"
      fill="none"
      stroke="currentColor"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
    >
      {/* Tutup botol */}
      <rect x="10" y="8" width="17" height="5.5" rx="1.8" strokeWidth="2.5" />
      {/* Badan botol obat */}
      <path
        d="M12.5 13.5 V17.5 L7.8 22.2 C6.6 23.4 6 25 6 26.8 V46 C6 48.5 8 50.5 10.5 50.5 H12.2"
        strokeWidth="2.5"
      />
      <path
        d="M24.5 13.5 V17.5 L29.2 22.2 C30.4 23.4 31 25 31 26.8 V46 C31 48 29.8 49.6 28 50.2"
        strokeWidth="2.5"
      />
      {/* Garis label botol */}
      <line x1="6" y1="26" x2="31" y2="26" strokeWidth="2.2" />
      <line x1="6" y1="42.5" x2="31" y2="42.5" strokeWidth="2.2" />
      <text
        x="18.5"
        y="33.5"
        textAnchor="middle"
        fill="currentColor"
        stroke="none"
        fontSize="5.8"
        fontWeight="800"
        fontFamily="Plus Jakarta Sans, system-ui, sans-serif"
      >
        SIDE
      </text>
      <text
        x="18.5"
        y="39.8"
        textAnchor="middle"
        fill="currentColor"
        stroke="none"
        fontSize="5.2"
        fontWeight="800"
        fontFamily="Plus Jakarta Sans, system-ui, sans-serif"
      >
        EFFECT
      </text>

      {/* Blister pil miring di belakang kanan botol */}
      <path
        d="M31 20 L36.8 9.2 C37.8 7.5 39.8 6.9 41.5 7.8 L54.8 14.8 C56.5 15.7 57.1 17.8 56.2 19.5 L49.5 32.5"
        strokeWidth="2.5"
      />
      <circle cx="40.5" cy="15.2" r="3" strokeWidth="2" />
      <line x1="38.7" y1="16.4" x2="42.3" y2="14" strokeWidth="1.8" />
      <circle cx="49" cy="19.8" r="3" strokeWidth="2" />
      <line x1="47.2" y1="21" x2="50.8" y2="18.6" strokeWidth="1.8" />
      <circle cx="36.5" cy="23.5" r="3" strokeWidth="2" />
      <line x1="34.7" y1="24.7" x2="38.3" y2="22.3" strokeWidth="1.8" />
      <circle cx="45" cy="28" r="3" strokeWidth="2" />
      <line x1="43.2" y1="29.2" x2="46.8" y2="26.8" strokeWidth="1.8" />

      {/* Dua kapsul kecil di kiri bawah */}
      <g transform="translate(17.5 51.5) rotate(-42)">
        <rect x="-6.5" y="-3" width="13" height="6" rx="3" strokeWidth="2.2" />
        <line x1="0" y1="-3" x2="0" y2="3" strokeWidth="2" />
      </g>
      <g transform="translate(26 55.5)">
        <rect x="-6.5" y="-3" width="13" height="6" rx="3" strokeWidth="2.2" />
        <line x1="0" y1="-3" x2="0" y2="3" strokeWidth="2" />
      </g>

      {/* Segitiga peringatan di kanan bawah */}
      <path
        d="M44.2 37.5 Q46 34.4 47.8 37.5 L57.2 53.8 Q58.8 56.5 55.6 56.5 H36.4 Q33.2 56.5 34.8 53.8 Z"
        strokeWidth="2.5"
      />
      <line x1="46" y1="43" x2="46" y2="49.2" strokeWidth="2.6" />
      <circle cx="46" cy="53" r="1.4" fill="currentColor" stroke="none" />
    </svg>
  );
}

/**
 * RefIkon2 (Kanan): Ikon outline panah siklus interaksi dengan kapsul, tablet berbelah,
 * dan dua lingkaran peringatan tanda seru (Kartu "Periksa Interaksi Multi-Obat").
 */
export function InteractionIcon({ className }: IconProps) {
  return (
    <svg
      viewBox="0 0 64 64"
      fill="none"
      stroke="currentColor"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
    >
      {/* Kapsul miring di kiri atas */}
      <g transform="rotate(-45 15.5 15.5)">
        <rect x="5.5" y="10" width="20" height="11" rx="5.5" strokeWidth="2.6" />
        <line x1="15.5" y1="10" x2="15.5" y2="21" strokeWidth="2.6" />
        <path d="M18.6 13.4 H20.2 A2.1 2.1 0 0 1 22.3 15.5" strokeWidth="2" />
      </g>

      {/* Tablet bulat berbelah di kiri bawah */}
      <circle cx="15.5" cy="48.5" r="9.5" strokeWidth="2.6" />
      <line x1="9" y1="55" x2="22" y2="42" strokeWidth="2.6" />

      {/* Lingkaran peringatan atas kanan */}
      <circle cx="49.5" cy="15" r="8.8" strokeWidth="2.6" />
      <line x1="49.5" y1="10.6" x2="49.5" y2="15.8" strokeWidth="2.6" />
      <circle cx="49.5" cy="19.4" r="1.4" fill="currentColor" stroke="none" />

      {/* Lingkaran peringatan bawah kanan */}
      <circle cx="49.5" cy="49" r="8.8" strokeWidth="2.6" />
      <line x1="49.5" y1="44.6" x2="49.5" y2="49.8" strokeWidth="2.6" />
      <circle cx="49.5" cy="53.4" r="1.4" fill="currentColor" stroke="none" />

      {/* Panah siklus interaksi di tengah */}
      <path d="M21 29.5 A11.5 11.5 0 0 1 42.5 26" strokeWidth="2.6" />
      <polyline points="37.2,27.2 42.8,26.6 42.2,21" strokeWidth="2.6" />

      <path d="M43 34.5 A11.5 11.5 0 0 1 21.5 38" strokeWidth="2.6" />
      <polyline points="26.8,36.8 21.2,37.4 21.8,43" strokeWidth="2.6" />
    </svg>
  );
}
