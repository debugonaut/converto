import 'dart:convert';
import 'dart:io';

import 'package:converto/models/gui/tool_definition.dart';
import 'package:converto/services/gui/gui_executor.dart';

/// Runs image-editor requests from the Python audit through the desktop worker.
Future<void> main() async {
  await for (final line
      in stdin.transform(utf8.decoder).transform(const LineSplitter())) {
    final data = jsonDecode(line) as Map<String, dynamic>;
    final directory = Directory(data['directory'] as String);
    final request = GuiRequest(
      tool: ToolId.editImage,
      paths: List<String>.from(data['inputs'] as List),
      outputDirectory: directory.path,
      options: Map<String, Object>.from(data['options'] as Map),
      outputName: data['outputName'] as String?,
    );
    final response = <String, Object?>{};
    final clock = Stopwatch()..start();
    var cancelled = false;
    try {
      final result = await GuiExecutor.run(
        request,
        isCancelled: () => cancelled,
        onProgress: (value, _) {
          if (data['cancelAfterFirst'] == true && value >= 0.475) {
            cancelled = true;
          }
        },
      );
      response.addAll({
        'outputs': result.outputs,
        'sources': result.sourcePaths,
        'details': result.details,
        'metrics': result.metrics.toMap(),
      });
    } on GuiCancelled {
      response['cancelled'] = true;
    } catch (error) {
      response['error'] = error.toString();
    }
    response['elapsedMs'] = clock.elapsedMicroseconds / 1000;
    response['files'] = directory.existsSync()
        ? directory.listSync().map((entry) => entry.path).toList()
        : <String>[];
    stdout.writeln(jsonEncode(response));
  }
}
