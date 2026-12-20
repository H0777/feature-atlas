// Offline, single-shot analyzer. The only project input is UTF-8 JSON on stdin.
// The in-memory analyzer cannot discover host package configs, plugins or files.
import 'dart:convert';
import 'dart:ffi';
import 'dart:io';

import 'package:analyzer/dart/analysis/analysis_context_collection.dart';
import 'package:analyzer/dart/analysis/results.dart';
import 'package:analyzer/dart/ast/ast.dart';
import 'package:analyzer/dart/ast/visitor.dart';
import 'package:analyzer/dart/element/element.dart';
import 'package:analyzer/diagnostic/diagnostic.dart';
import 'package:analyzer/file_system/memory_file_system.dart';
import 'package:ffi/ffi.dart';
import 'package:path/path.dart' as paths_api;

const root = '/selected/';
typedef Key = (String, String, int);
typedef Link = (Key, Key, String);

Key fileKey(String path) => (path, 'file', 0);
Key? keyOf(Element? element) {
  if (element == null) return null;
  final base = element.baseElement;
  final fragment = base.firstFragment;
  final path = fragment.libraryFragment?.source.fullName;
  if (path == null || !path.startsWith(root)) return null;
  return (path, base.kind.name, fragment.offset);
}

class Graph {
  final nodes = <Key, List<Object>>{};
  final links = <Link>{};
  final ambiguous = <Key>{};
  bool partial = false;

  void add(Key key, String kind, String label, int line) {
    if (nodes.containsKey(key)) {
      ambiguous.add(key);
      partial = true;
      return;
    }
    if (nodes.length >= 30000 || label.length > 10000)
      throw StateError('limit');
    nodes[key] = [key.$1.substring(root.length), kind, label, line];
  }

  void edge(Key from, Key? to, String relation) {
    if (to == null) return;
    links.add((from, to, relation));
    if (links.length > 90000) throw StateError('limit');
  }

  Map<String, Object> export() {
    for (final key in ambiguous) {
      nodes.remove(key);
    }
    final ids = {for (final (i, k) in nodes.keys.indexed) k: i};
    return {
      'partial': partial,
      'nodes': nodes.values.toList(),
      'edges': [
        for (final (source, target, relation) in links)
          if (ids.containsKey(source) && ids.containsKey(target))
            [ids[source], ids[target], relation],
      ],
    };
  }
}

class Scan extends RecursiveAstVisitor<void> {
  final Graph graph;
  final ResolvedUnitResult unit;
  Key current;
  Scan(this.graph, this.unit) : current = fileKey(unit.path);

  void declaration(Declaration node, String kind) {
    final element = node.declaredFragment?.element;
    final key = keyOf(element);
    if (key == null || element == null || element.name == null) {
      graph.partial = true;
      return;
    }
    final parent = current;
    final name = element.displayName;
    final label = switch (kind) {
      'method' => '.${name}()',
      'callable' => '${name}()',
      _ => name,
    };
    if (label.isEmpty) {
      graph.partial = true;
      return;
    }
    graph.add(key, kind, label, unit.lineInfo.getLocation(key.$3).lineNumber);
    graph.edge(parent, key, 'contains');
    current = key;
    node.visitChildren(this);
    current = parent;
  }

  @override
  void visitFunctionDeclaration(FunctionDeclaration node) =>
      declaration(node, 'callable');
  @override
  void visitMethodDeclaration(MethodDeclaration node) =>
      declaration(node, 'method');
  @override
  void visitConstructorDeclaration(ConstructorDeclaration node) =>
      declaration(node, 'callable');
  @override
  void visitClassDeclaration(ClassDeclaration node) =>
      declaration(node, 'type');
  @override
  void visitMixinDeclaration(MixinDeclaration node) =>
      declaration(node, 'type');
  @override
  void visitEnumDeclaration(EnumDeclaration node) => declaration(node, 'type');
  @override
  void visitExtensionDeclaration(ExtensionDeclaration node) {
    if (node.name == null) {
      super.visitExtensionDeclaration(node);
    } else {
      declaration(node, 'type');
    }
  }

  @override
  void visitExtendsClause(ExtendsClause node) {
    graph.edge(current, keyOf(node.superclass.element), 'inherits');
    super.visitExtendsClause(node);
  }

  @override
  void visitWithClause(WithClause node) {
    for (final mixin in node.mixinTypes) {
      graph.edge(current, keyOf(mixin.element), 'mixes_in');
    }
    super.visitWithClause(node);
  }

  @override
  void visitImplementsClause(ImplementsClause node) {
    for (final type in node.interfaces) {
      graph.edge(current, keyOf(type.element), 'implements');
    }
    super.visitImplementsClause(node);
  }

  @override
  void visitImportDirective(ImportDirective node) {
    final path =
        node.libraryImport?.importedLibrary?.firstFragment.source.fullName;
    if (path != null && path.startsWith(root)) {
      graph.edge(current, fileKey(path), 'imports');
    }
  }

  @override
  void visitMethodInvocation(MethodInvocation node) {
    final target = node.methodName.element;
    if (target is ExecutableElement) {
      graph.edge(current, keyOf(target), 'calls');
    }
    super.visitMethodInvocation(node);
  }

  @override
  void visitInstanceCreationExpression(InstanceCreationExpression node) {
    final target = node.constructorName.element;
    if (target != null) {
      if (!target.isOriginDeclaration) {
        graph.edge(current, keyOf(target.enclosingElement), 'instantiates');
      } else {
        graph.edge(current, keyOf(target), 'calls');
      }
    }
    super.visitInstanceCreationExpression(node);
  }

  @override
  void visitFunctionExpressionInvocation(FunctionExpressionInvocation node) {
    graph.edge(current, keyOf(node.element), 'calls');
    super.visitFunctionExpressionInvocation(node);
  }
}

// The AOT runtime already has threads. Apply one filter atomically to all of
// them (TSYNC). Only in-memory analysis and existing stdio are needed. No
// open, socket, process creation or execution syscall is allowed.
final class _ArgCmp extends Struct {
  @Uint32()
  external int arg;
  @Int32()
  external int op;
  @Uint64()
  external int mask;
  @Uint64()
  external int value;
}

void _linuxConfine() {
  if (Abi.current() != Abi.linuxArm64 && Abi.current() != Abi.linuxX64) {
    throw UnsupportedError('unsupported Linux architecture');
  }
  final lib = DynamicLibrary.open('libseccomp.so.2');
  final init = lib
      .lookupFunction<
        Pointer<Void> Function(Uint32),
        Pointer<Void> Function(int)
      >('seccomp_init');
  final release = lib
      .lookupFunction<
        Void Function(Pointer<Void>),
        void Function(Pointer<Void>)
      >('seccomp_release');
  final load = lib
      .lookupFunction<
        Int32 Function(Pointer<Void>),
        int Function(Pointer<Void>)
      >('seccomp_load');
  final set = lib
      .lookupFunction<
        Int32 Function(Pointer<Void>, Int32, Uint32),
        int Function(Pointer<Void>, int, int)
      >('seccomp_attr_set');
  final resolve = lib
      .lookupFunction<
        Int32 Function(Pointer<Utf8>),
        int Function(Pointer<Utf8>)
      >('seccomp_syscall_resolve_name');
  final add = lib
      .lookupFunction<
        Int32 Function(Pointer<Void>, Uint32, Int32, Uint32, Pointer<_ArgCmp>),
        int Function(Pointer<Void>, int, int, int, Pointer<_ArgCmp>)
      >('seccomp_rule_add_array');
  const allow = 0x7fff0000;
  const deny = 0x00050000; // SCMP_ACT_ERRNO
  final ctx = init(deny | 1); // EPERM
  if (ctx == nullptr) throw StateError('seccomp initialization failed');
  final threads = calloc<_ArgCmp>();
  try {
    if (set(ctx, 4, 1) != 0) throw StateError('seccomp TSYNC failed');
    // Permit pthreads with CLONE_THREAD only. Return ENOSYS for clone3,
    // whose flags live behind a pointer, so libc uses the checked clone.
    const maskedEqual = 7; // SCMP_CMP_MASKED_EQ
    const cloneThread = 0x10000;
    threads.ref
      ..arg = 0
      ..op = maskedEqual
      ..mask = cloneThread
      ..value = cloneThread;
    const calls = '''
      read write readv writev close fcntl ioctl lseek fstat newfstatat getcwd
      epoll_wait epoll_pwait epoll_ctl epoll_create1 poll ppoll
      pipe pipe2 eventfd2 timerfd_create timerfd_settime timerfd_gettime
      mmap munmap mprotect mremap madvise brk futex sched_yield sched_getaffinity
      clock_gettime clock_getres clock_nanosleep nanosleep gettimeofday
      rt_sigprocmask rt_sigreturn rt_sigaction sigaltstack getrandom
      clone clone3 rseq set_robust_list getpid gettid getrusage exit exit_group
    ''';
    for (final name in calls.trim().split(RegExp(r'\s+'))) {
      final text = name.toNativeUtf8();
      final number = resolve(text);
      malloc.free(text);
      if (number < 0) continue; // Absent on this ABI. Still denied by default.
      final action = name == 'clone3' ? deny | 38 : allow;
      final check = name == 'clone';
      if (add(ctx, action, number, check ? 1 : 0, check ? threads : nullptr) !=
          0) {
        throw StateError('seccomp rule failed');
      }
    }
    if (load(ctx) != 0) throw StateError('seccomp enforcement failed');
  } finally {
    calloc.free(threads);
    release(ctx);
  }
}

// Activate the same irreversible process-local confinement as the Graphify
// worker. The analyzer uses no host paths, including paths named in imports.
void confine() {
  if (Platform.isWindows) {
    // The parent supplies an AppContainer at process creation. Check the
    // current process token before accepting any request bytes.
    final query = DynamicLibrary.open('advapi32.dll').lookupFunction<
        Int32 Function(IntPtr, Uint32, Pointer<Uint32>, Uint32, Pointer<Uint32>),
        int Function(int, int, Pointer<Uint32>, int, Pointer<Uint32>)
    >('GetTokenInformation');
    final flag = calloc<Uint32>();
    final length = calloc<Uint32>();
    try {
      if (query(-4, 29, flag, 4, length) == 0 || flag.value != 1) {
        throw StateError('Windows AppContainer required');
      }
    } finally {
      calloc.free(flag);
      calloc.free(length);
    }
    return;
  }
  if (Platform.isLinux) {
    _linuxConfine();
    return;
  }
  if (!Platform.isMacOS) throw UnsupportedError('sandbox unavailable');
  final sandbox = DynamicLibrary.open('/usr/lib/libsandbox.1.dylib');
  final activate = sandbox
      .lookupFunction<
        Int32 Function(Pointer<Utf8>, Uint64, Pointer<Pointer<Utf8>>),
        int Function(Pointer<Utf8>, int, Pointer<Pointer<Utf8>>)
      >('sandbox_init');
  const rules =
      '(version 1)(allow default)(deny network*)'
      '(deny process-fork)(deny process-exec)(deny file-read*)(deny file-write*)'
      '(allow file-read-metadata (literal "/"))'
      '(allow file-read* file-write* (literal "/dev/null"))';
  final profile = rules.toNativeUtf8();
  final error = calloc<Pointer<Utf8>>();
  if (activate(profile, 0, error) != 0) throw StateError('sandbox failed');
  calloc.free(error);
  malloc.free(profile);
}

Future<void> runWorker(String sdkData) async {
  confine();
  final request = jsonDecode(await stdin.transform(utf8.decoder).join()) as Map;
  if (request['probe'] == true) {
    stdout.write('atlas-dart-ready');
    return;
  }
  final files = (request['files'] as Map).cast<String, String>();
  final package = request['package'] as String?;
  final fs = MemoryResourceProvider(
    context: paths_api.Context(style: paths_api.Style.posix, current: '/'),
  );
  final sdk =
      jsonDecode(utf8.decode(gzip.decode(base64Decode(sdkData)))) as Map;
  for (final entry in sdk.entries) {
    fs.newFile('/sdk/${entry.key}', entry.value as String);
  }
  final paths = <String>[];
  for (final entry in files.entries) {
    final path = root + entry.key;
    if (fs.pathContext.normalize(path) != path || !path.endsWith('.dart')) {
      throw FormatException('invalid path');
    }
    fs.newFile(path, entry.value);
    paths.add(path);
  }
  if (package != null) {
    fs.newFile(
      '${root}.dart_tool/package_config.json',
      jsonEncode({
        'configVersion': 2,
        'packages': [
          {'name': package, 'rootUri': '../', 'packageUri': 'lib/'},
        ],
      }),
    );
  }
  final collection = AnalysisContextCollection(
    includedPaths: ['/selected'],
    resourceProvider: fs,
    sdkPath: '/sdk',
  );
  final graph = Graph();
  try {
    for (final path in paths) {
      graph.add(fileKey(path), 'file', path.split('/').last, 1);
      final session = collection.contextFor(path).currentSession;
      final result = await session.getResolvedUnit(path);
      if (result is ResolvedUnitResult) {
        if (result.diagnostics.any(
          (error) => error.severity == Severity.error,
        )) {
          graph.partial = true;
        }
        result.unit.accept(Scan(graph, result));
      } else {
        graph.partial = true;
      }
    }
    final encoded = utf8.encode(jsonEncode(graph.export()));
    if (encoded.length > 24 * 1024 * 1024) throw StateError('limit');
    stdout.add(encoded);
  } finally {
    await collection.dispose();
  }
}
