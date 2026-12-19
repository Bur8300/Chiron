import { tr } from "../i18n/tr";


export function Brand() {
  return (
    <span className="brand">
      <span className="brand-mark">
        <svg aria-hidden="true" viewBox="0 0 40 40" width="37" height="37">
          {[0,1,2,3].map(i=><path key={i} d="M32 9 A16 16 0 1 0 32 31" transform={"rotate("+i*16+" 20 20) scale("+(1-i*.19)+") translate("+(20/(1-i*.19)-20)+" "+(20/(1-i*.19)-20)+")"} stroke="currentColor" strokeWidth="3.6" fill="none"/>)}
        </svg>
      </span>
      <span>
        {tr.brand}

      </span>
    </span>
  );
}
