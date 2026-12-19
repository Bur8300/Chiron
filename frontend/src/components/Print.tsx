// Parametric line drawings for the course covers.
export function Print({variant=0}:{variant?:number}){
 return <svg aria-hidden="true" className="print" viewBox="0 0 240 200" fill="none" stroke="currentColor" strokeWidth="1.35">
 {Array.from({length:32},(_,i)=>{
 const angle=i*Math.PI/16;
 switch(variant%3){
 case 0:return <ellipse key={i} cx={120+25*Math.cos(angle)} cy={100+25*Math.sin(angle)} rx="78" ry="35" transform={"rotate("+i*11.25+" 120 100)"}/>;
 case 1:return <rect key={i} x={35+i*1.5} y={15+i*1.5} width={170-3*i} height={170-3*i} transform={"rotate("+i*2.6+" 120 100)"}/>;
 default:return <path key={i} d={"M10 "+(35+i*4)+" C100 "+(-120+i*12)+" 140 "+(320-i*12)+" 230 "+(35+i*4)}/>;
 }
 })}
 </svg>
}
