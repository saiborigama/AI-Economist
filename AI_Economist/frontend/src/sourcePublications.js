// Use the publisher associated with the actual linked URL; never guess from a citation number.
const publishers = {
  "autopunditz.com": "Auto Punditz",
  "thebikejunction.com": "BikeJunction",
  "honda2wheelersindia.com": "Honda Motorcycle & Scooter India",
  "hdfc.bank.in": "HDFC Bank",
  "hdfcbank.com": "HDFC Bank",
  "heromotocorp.com": "Hero MotoCorp",
  "autocarindia.com": "Autocar India",
  "autocarpro.in": "Autocar Professional",
  "rushlane.com": "RushLane",
  "bikedekho.com": "BikeDekho",
  "carhp.in": "CarHP",
  "stockanalysis.com": "Stock Analysis",
  "teluguautotalks.com": "Telugu Auto Talks",
  "tvsmotor.com": "TVS Motor Company",
  "bookmybike.in": "BookMyBike",
  "siam.in": "SIAM",
  "fada.in": "FADA",
  "rbi.org.in": "Reserve Bank of India",
  "pib.gov.in": "Press Information Bureau",
  "reuters.com": "Reuters",
  "economictimes.indiatimes.com": "The Economic Times",
  "business-standard.com": "Business Standard",
  "livemint.com": "Mint",
  "thehindubusinessline.com": "The Hindu BusinessLine",
  "vahan.parivahan.gov.in": "VAHAN",
  "timesofindia.indiatimes.com": "The Times of India",
  "economictimes.com": "The Economic Times",
  "financialexpress.com": "Financial Express",
  "moneycontrol.com": "Moneycontrol",
  "thehindu.com": "The Hindu",
  "indianexpress.com": "The Indian Express",
  "hindustantimes.com": "Hindustan Times",
  "ndtv.com": "NDTV",
  "carwale.com": "CarWale",
  "bikewale.com": "BikeWale",
  "zigwheels.com": "ZigWheels",
  "bajajauto.com": "Bajaj Auto",
  "tatamotors.com": "Tata Motors",
  "marutisuzuki.com": "Maruti Suzuki",
  "mahindra.com": "Mahindra & Mahindra",
  "trai.gov.in": "TRAI",
  "mospi.gov.in": "Ministry of Statistics and Programme Implementation",
  "icra.in": "ICRA",
  "crisil.com": "CRISIL",
  "sbi.co.in": "State Bank of India",
  "ackodrive.com": "ACKO Drive",
  "carandbike.com": "car&bike",
  "gaadiwaadi.com": "GaadiWaadi",
  "indianautosblog.com": "Indian Autos Blog",
  "motorbeam.com": "MotorBeam"
};
const generic = /^\s*(?:(?:source|reference|citation|link|article|publisher|publication)[\s:#_-]*(?:\d+|[ivxlcdm]+)?|\d+)\s*$/i;
export function publicationName(url,label=""){
  if(label && !generic.test(label) && !/^(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)+$/i.test(label)) return label;
  try {
    const u=new URL(url);
    if(!["http:","https:"].includes(u.protocol)||u.username||u.password) return "Publication name unavailable";
    const host=u.hostname.replace(/^www\./,"");
    const domain=Object.keys(publishers).sort((a,b)=>b.length-a.length).find(d=>host===d||host.endsWith("."+d));
    return domain?publishers[domain]:["vertexaisearch.cloud.google.com","google.com"].includes(host)?"Publication name unavailable":host;
  } catch { return "Publication name unavailable"; }
}
export function neutralReferences(text){
  return String(text??"").replace(/\[(?:source|reference|citation)\s*#?\s*\d+\](?!\()/gi,"").replace(/\b(?:source|reference|citation)\s*#?\s*\d+\b/gi,"the cited publication");
}
