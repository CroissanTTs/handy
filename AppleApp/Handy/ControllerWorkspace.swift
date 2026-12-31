import Combine
import OfficeDisplayCore
import SwiftUI

/// One window owns its tabs and its unconnected form. A tab never changes its
/// target to switch devices. Only its own Remote has access to its connection.
@MainActor
final class ControllerWorkspace: ObservableObject {
    struct Page: Identifiable {
        let id = UUID()
        let remote: Remote

        /// A desktop request can be granted display access alone. Do not
        /// infer the grant from canInput, which is false for every parked page.
        @MainActor var grantedMode: PCMode {
            remote.mode == .desktop && remote.features?.input == false ? .view : remote.mode
        }
    }

    @Published private(set) var current: Page
    @Published private(set) var tabs: [Page] = []
    @Published var panel: ComputerPanel? {
        didSet { updateCover() }
    }
    @Published private(set) var showingFiles = false
    @Published var adding = false
    @Published private(set) var revealClient = UUID()
    // A parked tab may close before its view is shown again. Keep only the
    // notice, never a retained desktop or authentication secret. Present from
    // the directory once it is safe to interact with this particular window.
    @Published private var interruptions: [Remote.Interruption] = []
    var interruption: Remote.Interruption? {
        guard canSwitch, !current.remote.busy, current.remote.occupancy == nil,
              current.remote.invitation == nil, clientVisible else { return nil }
        return interruptions.first
    }

    func respondToInterruption(_ id: UUID, retry: Bool) {
        guard let item = interruption, item.id == id else { return }
        if !retry { interruptions.removeFirst(); return }
        guard item.canRetry, !current.remote.isParked else { return }
        if openExisting(item.host, mode: item.mode) || current.remote.retryInterrupted(item) {
            interruptions.removeFirst()
        } else {
            interruptions[0] = item.invalidated()
        }
    }

    let filePage: Remote
    private var detachedForm: Page?
    private var subscriptions: [UUID: AnyCancellable] = [:]
    private var clientVisible = true
    private var windowActive = true
    #if os(iOS)
    private var phase: ScenePhase = .active
    #else
    weak var window: NSWindow?
    #endif

    init(initial: Remote) {
        // showFiles loads the current directory immediately before display.
        filePage = initial.newPage(loadDirectory: false)
        filePage.address = ""
        current = Page(remote: initial)
        observe(current)
    }

    private func observe(_ page: Page) {
        let id = page.id
        page.remote.onInterruption = { [weak self] item in
            guard let self, self.subscriptions[id] != nil else { return }
            self.interruptions.removeAll { $0.host == item.host && $0.mode == item.mode }
            if id == self.current.id { self.interruptions.insert(item, at: 0) }
            else { self.interruptions.append(item) }
        }
        subscriptions[id] = page.remote.$busy.removeDuplicates().sink { [weak self] _ in
            // Published emits before the write. Wait for the actual session to
            // be installed, including file-only and diagnostic exclusions.
            Task { @MainActor [weak self] in self?.synchronize(id) }
        }
    }

    func synchronize(_ id: UUID) {
        if id == current.id && current.remote.canKeepTab {
            if !tabs.contains(where: { $0.id == id }) { tabs.append(current) }
        } else if let index = tabs.firstIndex(where: { $0.id == id }), !tabs[index].remote.busy {
            tabs.remove(at: index)
            if current.id != id { subscriptions[id] = nil }
        }
    }

    var canSwitch: Bool {
        let remote = current.remote
        return panel == nil && !adding && !showingFiles && remote.fileTarget == nil &&
            remote.actionToken == nil && (!remote.busy || remote.canKeepTab)
    }

    var settingsRemote: Remote {
        if !current.remote.busy { return current.remote }
        return form().remote
    }

    private func form() -> Page {
        if let detachedForm { return detachedForm }
        let page = Page(remote: current.remote.newPage())
        page.remote.selectPage(false)
        detachedForm = page
        observe(page)
        return page
    }

    func newTab() {
        guard !adding, panel == nil, current.remote.fileTarget == nil, filePage.fileTarget == nil,
              current.remote.actionToken == nil else { return }
        #if os(macOS)
        guard window?.attachedSheet == nil else { return }
        #endif
        if current.remote.busy || showingFiles || !clientVisible {
            revealClient = UUID()
            showDevices()
        } else {
            adding = true
        }
    }

    func showDevices() {
        guard panel == nil, current.remote.fileTarget == nil else { return }
        if showingFiles {
            guard filePage.fileTarget == nil else { return }
            if filePage.busy { filePage.disconnect() }
            showingFiles = false
            current.remote.refreshSavedHosts()
        }
        guard canSwitch, current.remote.busy else { return }
        synchronize(current.id)
        activateForm()
    }

    func showFiles() {
        guard canSwitch else { return }
        showDevices()
        guard !current.remote.busy else { return }
        filePage.address = ""
        filePage.strategy = current.remote.strategy
        filePage.refreshSavedHosts()
        showingFiles = true
    }

    func openFiles(_ host: String) {
        guard canSwitch, current.remote.devices.contains(host) else { return }
        showFiles()
        guard showingFiles else { return }
        filePage.selectComputer(host)
        guard filePage.selectedHost == host else { return }
        filePage.connect(files: true)
    }

    func existing(_ host: String, mode: PCMode) -> Page? {
        tabs.first {
            $0.remote.busy && $0.remote.savesBinding && $0.remote.selectedHost == host &&
            $0.remote.mode == mode
        }
    }

    // A saved device's primary display action may return to a read-only
    // session. Keep the original mode and identity, even if the row changes.
    func savedDisplay(_ host: String) -> Page? {
        existing(host, mode: .desktop) ?? existing(host, mode: .view)
    }

    func resumeDisplay(_ id: UUID, host: String) {
        let form = current.remote
        guard !form.busy, form.selectedHost == host, form.invitation == nil,
              form.occupancy == nil, interruption == nil, savedDisplay(host)?.id == id else { return }
        select(id)
    }

    @discardableResult
    func openExisting(_ host: String, mode: PCMode) -> Bool {
        guard canSwitch, let page = existing(host, mode: mode) else { return false }
        select(page.id)
        return true
    }

    func cycle(_ step: Int) {
        guard canSwitch, !tabs.isEmpty else { return }
        if !clientVisible { revealClient = UUID() }
        let index = tabs.firstIndex { $0.id == current.id } ?? (step > 0 ? -1 : 0)
        select(tabs[(index + step + tabs.count) % tabs.count].id)
    }

    func select(_ id: UUID) {
        guard canSwitch, id != current.id, let page = tabs.first(where: { $0.id == id }),
              page.remote.busy else { return }
        activate(page)
    }

    private func activateForm() {
        // A new form reads the latest directory in Remote.init. A form
        // reused from settings or another tab can have missed changes.
        let fresh = detachedForm == nil
        activate(form(), freshDirectory: fresh)
    }

    private func activate(_ page: Page, freshDirectory: Bool = false) {
        guard page.id != current.id else { return }
        let old = current
        // Bound retained desktop pixels to the returning page and the page
        // being parked. Other tabs keep only the session and local viewport.
        for tab in tabs where tab.id != page.id && tab.id != old.id {
            tab.remote.discardPicture()
        }
        old.remote.selectPage(false)
        if !old.remote.busy {
            if let previous = detachedForm, previous.id != old.id {
                subscriptions[previous.id] = nil
            }
            detachedForm = old
        }
        if detachedForm?.id == page.id { detachedForm = nil }
        #if os(macOS)
        old.remote.controllerWindow = nil
        page.remote.controllerWindow = window
        page.remote.windowActivity(windowActive)
        if !freshDirectory { page.remote.refreshSavedHosts() }
        #else
        old.remote.sceneActivity(false)
        page.remote.sceneChanged(phase)
        #endif
        current = page
        updateCover()
        page.remote.selectPage(true)
    }

    func close(_ id: UUID) {
        guard canSwitch, let index = tabs.firstIndex(where: { $0.id == id }) else { return }
        let page = tabs.remove(at: index)
        if current.id == id {
            if tabs.isEmpty { activateForm() }
            else { activate(tabs[min(index, tabs.count - 1)]) }
        }
        subscriptions[id] = nil
        page.remote.disconnect()
    }

    func closeAll(_ reason: String = "已断开") {
        let pages = tabs + (tabs.contains { $0.id == current.id } ? [] : [current])
        tabs.removeAll()
        interruptions.removeAll()
        panel = nil
        adding = false
        showingFiles = false
        if filePage.fileTarget != nil || filePage.busy { filePage.disconnect() }
        for page in pages {
            #if os(macOS)
            page.remote.clearComparisonSummary()
            #endif
            if page.id != current.id { subscriptions[page.id] = nil }
            page.remote.disconnect(reason)
        }
    }

    func setClientVisible(_ value: Bool) {
        clientVisible = value
        updateCover()
    }

    private func updateCover() {
        current.remote.setObscured(!clientVisible || panel != nil)
        filePage.setObscured(!clientVisible || panel != nil)
    }

    // With no visible desktop, just the current tab needs a return picture.
    // Keep all sockets, authority and per-tab viewports independent.
    private func trimParkedPictures() {
        // An active Mac may keep only a viewport. Do not let the previously
        // parked Windows page become its substitute when the app backgrounds.
        for tab in tabs where tab.id != current.id { tab.remote.discardPicture() }
    }

    #if os(iOS)
    func sceneChanged(_ value: ScenePhase) {
        phase = value
        current.remote.sceneChanged(value, directoryVisible: !showingFiles)
        filePage.sceneChanged(value, directoryVisible: showingFiles)
        if value == .background { trimParkedPictures() }
    }
    #else
    func showSettings() {
        guard panel == nil, !adding, window?.attachedSheet == nil, current.remote.fileTarget == nil, filePage.fileTarget == nil,
              current.remote.actionToken == nil else { return }
        current.remote.releaseInputs()
        panel = .settings
    }

    func toggleFullScreen() {
        guard let window, window.attachedSheet == nil, window.isKeyWindow else { return }
        current.remote.releaseInputs()
        window.toggleFullScreen(nil)
    }

    func windowActivity(_ active: Bool) {
        // SwiftUI scene activity and AppKit key notifications may describe
        // the same focus change. Only the transition owns a directory read.
        guard windowActive != active else { return }
        windowActive = active
        current.remote.windowActivity(active)
        if active { current.remote.refreshSavedHosts() }
        else { trimParkedPictures() }
    }
    #endif
}

private struct WorkspaceKey: EnvironmentKey {
    static let defaultValue: ControllerWorkspace? = nil
}

extension EnvironmentValues {
    var handySessions: ControllerWorkspace? {
        get { self[WorkspaceKey.self] }
        set { self[WorkspaceKey.self] = newValue }
    }
}
