import AVFoundation
import Foundation

/// Keep capture and playback independent. Creating macOS Voice Processing I/O
/// changes the default device pair on some Macs, invalidating the tap format.
/// The worker matches speaker echo against the original Woof samples.
final class VoiceAudio: NSObject, AVAudioPlayerDelegate {
    private var engine: AVAudioEngine?
    private var player: AVAudioPlayer?
    private var current: String?
    private var send: (([String: Any]) -> Void)?
    var duplex: Bool { engine?.isRunning == true }

    func start(_ callback: @escaping ([String: Any]) -> Void) throws {
        guard engine == nil else { return }
        let session = AVAudioEngine()
        let input = session.inputNode
        let source = input.inputFormat(forBus: 0)
        guard source.sampleRate > 0, source.channelCount > 0 else {
            throw NSError(domain:"Moot.Audio",code:1,userInfo:[
                NSLocalizedDescriptionKey:"Connect a microphone and try again."
            ])
        }
        // nil uses the active hardware format at installation. Read the rate
        // from each delivered buffer so route changes cannot mislabel samples.
        input.installTap(onBus:0,bufferSize:1024,format:nil) { buffer,_ in
            guard let channel=buffer.floatChannelData?[0], buffer.frameLength>0 else {return}
            let count=Int(buffer.frameLength)
            let raw: Data
            if buffer.stride == 1 {
                raw=Data(bytes:channel,count:count*4)
            } else {
                raw=(0..<count).map {channel[$0*buffer.stride]}.withUnsafeBytes {Data($0)}
            }
            for offset in stride(from:0,to:raw.count,by:8192) {
                let chunk=raw.subdata(in:offset..<min(raw.count,offset+8192))
                callback(["op":"audio","rate":buffer.format.sampleRate,"data":chunk.base64EncodedString()])
            }
        }
        do {try session.start()} catch {
            input.removeTap(onBus:0)
            throw error
        }
        engine=session
        send=callback
    }

    func receive(_ event:[String:Any]) -> Bool {
        guard let id=event["voiceID"] as? String else {return false}
        guard let path=event["voiceFile"] as? String else {
            if id == current {finish("stopped")}
            return true
        }
        finish("stopped")
        current=id
        guard duplex, let clip=try? AVAudioPlayer(contentsOf:URL(fileURLWithPath:path)) else {
            finish("failed")
            return true
        }
        player=clip
        clip.delegate=self
        guard clip.play() else {finish("failed");return true}
        send?(["op":"playback","id":id,"status":"began"])
        return true
    }
    func audioPlayerDidFinishPlaying(_ player:AVAudioPlayer,successfully flag:Bool) {
        if player === self.player {finish(flag ? "done":"failed")}
    }
    func audioPlayerDecodeErrorDidOccur(_ player:AVAudioPlayer,error:Error?) {
        if player === self.player {finish("failed")}
    }
    private func finish(_ status:String) {
        guard let id=current else {return}
        current=nil
        player?.delegate=nil
        player?.stop()
        player=nil
        send?(["op":"playback","id":id,"status":status])
    }
    func stop() {
        finish("stopped")
        engine?.stop()
        engine?.inputNode.removeTap(onBus:0)
        engine=nil
        send=nil
    }
}
