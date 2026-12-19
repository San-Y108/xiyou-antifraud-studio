import Foundation
import Vision
var summaries = [[String:Any]]()
for path in CommandLine.arguments.dropFirst() {
 let url = URL(fileURLWithPath:path)
 let txt = VNRecognizeTextRequest()
 txt.recognitionLevel = .accurate
 txt.usesLanguageCorrection = false
 txt.recognitionLanguages = ["zh-Hans","en-US"]
 txt.minimumTextHeight = 0.006
 let code = VNDetectBarcodesRequest()
 try VNImageRequestHandler(url:url,options:[:]).perform([txt,code])
 var hits = [[String:Any]]()
 for obs in txt.results ?? [] {
  if let c = obs.topCandidates(1).first {
   let r = obs.boundingBox
   hits.append(["text":c.string,"confidence":c.confidence,"xywh":[r.minX,1-r.maxY,r.width,r.height]])
  }
 }
 let barcodeCount = (code.results ?? []).count
 summaries.append(["path":path,"textHits":hits,"barcodeCount":barcodeCount])
 print(path,hits,barcodeCount)
}
let out=try JSONSerialization.data(withJSONObject:summaries,options:[.prettyPrinted,.sortedKeys,.withoutEscapingSlashes])
try out.write(to:URL(fileURLWithPath:"制片记录/素材文字条码复检.json"),options:.atomic)
