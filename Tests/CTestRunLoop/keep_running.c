#include "CTestRunLoop.h"

#include <CoreFoundation/CoreFoundation.h>
#include <stdlib.h>
#include <string.h>

// Keeps a test process running until its tests are done.
//
// Swift's async `main` runs the main run loop and, when that returns, ends the process with exit
// code 0. AppKit stops the main run loop with every event it posts itself (`-[NSEvent
// _postAtStart:]` calls `CFRunLoopStop`). So once a test has started AppKit, one stray event ended
// the whole bundle with hundreds of tests not run, and `swift test` called that a success.
//
// Here the loop Swift waits for never returns: on its first turn it runs a second one, which
// starts over whenever it is stopped. Only for the runner that ends the process itself once its
// tests are done: whoever else opens the bundle, XCTest above all, may wait for its own loop to
// return. Under another name the runner would go without this, and `make test` would notice.
__attribute__((constructor)) static void keep_main_run_loop_running(void) {
    if (strcmp(getprogname(), "swiftpm-testing-helper") != 0) {
        return;
    }
    CFRunLoopRef main_loop = CFRunLoopGetMain();
    CFRunLoopPerformBlock(main_loop, kCFRunLoopCommonModes, ^{
      for (;;) {
          CFRunLoopRun();
      }
    });
    CFRunLoopWakeUp(main_loop);
}
