package com.example.subliminalfrequencygenerator.data

import com.arthenica.ffmpegkit.FFmpegKit
import com.arthenica.ffmpegkit.FFprobeKit
import com.arthenica.ffmpegkit.ReturnCode
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

class SubliminalGenerator {

    suspend fun createSubliminal(
        voiceFilePath: String,
        musicFilePath: String,
        outputFilePath: String,
        subliminalVolume: Float = 0.1f // -20dB
    ): Boolean = withContext(Dispatchers.IO) {
        // Get media information to determine the duration of the files
        val voiceMediaInformation = FFprobeKit.getMediaInformation(voiceFilePath).mediaInformation
        val musicMediaInformation = FFprobeKit.getMediaInformation(musicFilePath).mediaInformation

        val voiceDuration = voiceMediaInformation.duration.toFloat()
        val musicDuration = musicMediaInformation.duration.toFloat()

        val longestDuration = maxOf(voiceDuration, musicDuration)

        // Construct the FFmpeg command
        val command = buildString {
            append("-i \"$musicFilePath\" -i \"$voiceFilePath\" ")
            append("-filter_complex \"")

            // Loop the shorter audio to match the longer one
            if (musicDuration < longestDuration) {
                append("[0:a]aloop=loop=-1:size=2e+09[bg];")
            } else {
                append("[0:a]anull[bg];")
            }

            if (voiceDuration < longestDuration) {
                append("[1:a]aloop=loop=-1:size=2e+09[voice];")
            } else {
                append("[1:a]anull[voice];")
            }

            // Set subliminal volume and merge the tracks
            append("[voice]volume=${subliminalVolume}[voice_subliminal];")
            append("[bg][voice_subliminal]amix=inputs=2:duration=longest[out]")
            append("\"") // end of filter_complex

            // Map the output of the filtergraph to the output file
            append(" -map \"[out]\"")

            // Set output format and path
            append(" -c:a libmp3lame -q:a 2 \"$outputFilePath\"")
        }

        val session = FFmpegKit.execute(command)
        return@withContext ReturnCode.isSuccess(session.returnCode)
    }
}
