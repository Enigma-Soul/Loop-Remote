import SwiftUI

@main
struct RemoteProbeApp: App {
    var body: some Scene {
        WindowGroup {
            NavigationStack {
                RemoteSimulationView()
            }
        }
    }
}
