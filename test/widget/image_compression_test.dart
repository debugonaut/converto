import 'dart:io';

import 'package:converto/core/theme/app_theme.dart';
import 'package:converto/models/gui/tool_definition.dart';
import 'package:converto/services/gui/gui_job_controller.dart';
import 'package:converto/ui/screens/tool_workspace.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:image/image.dart' as img;

void main() {
  for (final format in ['jpg', 'png']) {
    testWidgets('Image editor reports the size of a $format compression', (
      tester,
    ) async {
      final scratch = Directory.systemTemp.createTempSync('image-editor-test-');
      addTearDown(() => scratch.deleteSync(recursive: true));
      final input = File('${scratch.path}/receipt.$format');
      final image = img.Image(width: 192, height: 128);
      for (final pixel in image) {
        pixel.setRgb(pixel.x, pixel.y, (pixel.x + pixel.y) % 256);
      }
      final original = format == 'jpg'
          ? img.encodeJpg(image, quality: 5)
          : img.encodePng(image, level: 0);
      input.writeAsBytesSync(original);
      final job = GuiJobController();
      addTearDown(job.dispose);
      tester.view.physicalSize = const Size(1180, 840);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.darkTheme,
          home: Scaffold(
            body: ToolWorkspace(
              tool: ToolDefinition.byId(ToolId.editImage),
              paths: [input.path],
              job: job,
              outputDirectory: scratch.path,
              remember: false,
              onBack: () {},
              onPick: () async {},
              onChooseOutput: () async {},
              onPathsChanged: (_) {},
              onOpen: (_, {bool reveal = false}) async {},
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      final quality = find.widgetWithText(
        TextField,
        'JPEG / WebP quality (1–100)',
      );
      if (format == 'jpg') {
        expect(tester.widget<TextField>(quality).controller!.text, '85');
      } else {
        expect(quality, findsNothing);
      }
      final run = find.byKey(const Key('run-tool'));
      await tester.ensureVisible(run);
      await tester.runAsync(() async {
        await tester.tap(run);
        final clock = Stopwatch()..start();
        while (job.busy && clock.elapsed < const Duration(seconds: 15)) {
          await Future<void>.delayed(const Duration(milliseconds: 20));
        }
      });
      await tester.pumpAndSettle();
      expect(job.busy, isFalse);
      expect(job.error, isNull);
      expect(job.result?.outputs, hasLength(1));
      final destination = File(job.result!.outputs.single);
      final bytes = destination.readAsBytesSync();
      expect(input.readAsBytesSync(), original);
      expect(destination.path, isNot(input.path));
      if (format == 'jpg') {
        expect(bytes, original);
        expect(find.textContaining('Same size'), findsOneWidget);
        expect(find.textContaining('Original saved'), findsOneWidget);
      } else {
        expect(bytes.length, lessThan(original.length));
        expect(img.decodePng(bytes)!.getBytes(), image.getBytes());
        expect(find.textContaining('% smaller'), findsOneWidget);
      }
      expect(tester.takeException(), isNull);
    });
  }
}
