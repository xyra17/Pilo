export default function Sky() {
  return (
    <div className="sky" aria-hidden="true">
      <svg viewBox="0 0 1200 360" preserveAspectRatio="none" className="cloudscape">
        <defs>
          <linearGradient id="farcloud" x2="0" y2="1">
            <stop stopColor="var(--cloud)" stopOpacity=".48" />
            <stop offset="1" stopColor="var(--cloud)" stopOpacity=".06" />
          </linearGradient>
          <linearGradient id="nearcloud" x2=".16" y2="1">
            <stop stopColor="var(--cloud)" stopOpacity=".66" />
            <stop offset="1" stopColor="var(--cloud)" stopOpacity=".12" />
          </linearGradient>
        </defs>
        <path
          fill="url(#farcloud)"
          d="M0 108C96 94 128 146 134 174C220 153 279 201 294 241Q396 213 453 307C565 274 678 293 730 317C780 251 871 234 915 245C949 175 1022 157 1078 180C1094 121 1150 100 1200 107V360H0Z"
        />
        <path
          fill="url(#nearcloud)"
          d="M0 178Q62 169 96 220C150 206 197 226 219 272C299 256 360 313 371 350L765 372C824 294 891 286 929 302C948 260 1014 227 1071 244C1089 205 1144 178 1200 186V360H0Z"
        />
      </svg>
      <svg className="glints" viewBox="0 0 1000 750" preserveAspectRatio="xMidYMid slice">
        <defs>
          <path id="star" d="M0 -7 Q.6 -.7 5.6 0Q.8 .6 0 7 Q-.6 .7 -5.6 0Q-.7 -.8 0 -7Z" />
        </defs>
        <g fill="currentColor">
          <use href="#star" x="145" y="234" />
          <use href="#star" transform="translate(835 137) scale(.62)" />
          <use href="#star" x="889" y="339" />
          <use href="#star" transform="translate(316 125) scale(.6)" />
          <use href="#star" transform="translate(112 552) scale(.7)" />
          <circle cx="243" cy="162" r="1.65" />
          <circle cx="84" cy="311" r="1.8" />
          <circle cx="772" cy="255" r="1.4" />
          <circle cx="900" cy="476" r="1.6" />
          <circle cx="729" cy="125" r="1" />
        </g>
      </svg>
    </div>
  )
}
